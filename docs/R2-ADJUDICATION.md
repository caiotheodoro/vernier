# R2 conflicts C1 and C2: taxonomy, the consensus packet, the chain, and a dry run

`docs/PREREG-V2.md` is the specification of the second-rater study and is frozen; nothing here
changes it. `docs/R2-CONFLICTS.md` states the two open conflicts, the options and the four
commands a stage is held to. This file and `scripts/r2_adjudication.py` add what the owner
needs to choose between the options and to run the consensus pass: every check classified, what
a failure means for each option, a packet for the consensus stage, one command that says which
state a stage is in, and the order of work executed end to end on placeholders. Where this file
and `docs/R2-CONFLICTS.md` or `docs/R2-RUNBOOK.md` disagree, those files win.

It decides neither conflict. No second-rater label, extension label or consensus label exists.
Nothing below is a result. It needs a `docs/DECISIONS.md` entry when it is merged; none is
written on the worker branch, because entry numbers are assigned at integration. None of its
commands is part of `make validate`; `tests/test_r2_adjudication.py` runs in `make test` and
holds the committed records to what the commands write; `tests/test_r2_power.py` does the same
for `docs/R2-POWER-DESIGN.json`, and `tests/test_r2_power_rederive.py` for
`docs/R2-POWER-REDERIVATION.json`, its second derivation, and
`tests/test_r2_power_interval_rederive.py` for `docs/R2-POWER-INTERVAL-REDERIVATION.json`,
the second derivation of the interval's digits. `docs/R2-OWNER-PACKET.md` is the one page for the owner,
generated from those records.

## Commands

| command | what it does |
|---|---|
| `make r2-adjudication-design` | Rewrites `docs/R2-ADJUDICATION-DESIGN.json`: the taxonomy and the design arithmetic of R2-G1. `make check-r2-adjudication-design` compares. |
| `make r2-adjudication-packet RATER=<r2> MANIFEST=V2-ADJUDICATE-153 OUT=<dir> [R1=caio] [C1=..] [C2=..]` | Before the consensus pass. Writes the stage packet and session sheet of `make r2-stage-packet`, `adjudication-packet.json` and `ENTRY-SKELETON.md`. Issued only if every check below passes; issued once per directory. |
| `make r2-stage-chain DIR=<dir> [OPTION=..] [OUT=<file>] [PIN_STAGE=<sha256>] [PIN_ADJ=<sha256>] [PIN_REPORT=<sha256>]` | Any time. With `PIN_*`, also holds the two packets and `import.json` to the digests the decision entry holds. Re-runs the import check for the directory's packet, checks the adjudication packet and a saved `import.json` against the checkout, and prints the stage's state. Exits zero only on `stands`. |
| `make r2-adjudication-dry-run` | Rewrites `docs/R2-ADJUDICATION-DRYRUN.json`. `make check-r2-adjudication-dry-run` compares. |
| `make r2-adjudication-adversarial` | Rewrites `docs/R2-ADJUDICATION-ADVERSARIAL.json`: a finished placeholder stage altered case by case, and what the chain says of each. `make check-r2-adjudication-adversarial` compares. |
| `make r2-power` | Rewrites `docs/R2-POWER-DESIGN.json`: the exact hand-count tolerance, the registered interval at the bar, the probability of R2-G2's verdict on a grid. `make check-r2-power` compares. |
| `make r2-power-rederive` | Works every number of `docs/R2-POWER-DESIGN.json` out again with no code of `scripts/r2_power.py` and rewrites `docs/R2-POWER-REDERIVATION.json`; also runs the registered interval function on every table (minutes). Exits 1 if a value differs. `make check-r2-power-rederive` compares, in seconds. |
| `make r2-power-interval-rederive` | Replays the registered interval's resampling stream in a generator written in `scripts/r2_power_interval_rederive.py`, compares every interval end, point estimate and sentence of `interval_at_the_bar` with the exact result, places every end in the bootstrap's law over seeds, and rewrites `docs/R2-POWER-INTERVAL-REDERIVATION.json` (minutes, one process). Exits 1 if a value differs. `make check-r2-power-interval-rederive` compares the whole record (minutes); `make check-r2-power-interval-replay` compares everything but the law block (seconds). |
| `make r2-owner-packet` | Rewrites `docs/R2-OWNER-PACKET.md` from the committed records. `make check-r2-owner-packet` compares. |

The chain command looks for the report under the name `import.json` in the stage directory,
which is the name `docs/R2-CONFLICTS.md` gives `make r2-import-check ... OUT=<dir>/import.json`.

## The taxonomy

`docs/R2-ADJUDICATION-DESIGN.json`, key `taxonomy`. Every check that `make r2-import-check`,
the adjudication packet or the chain can emit has one kind (`check_kind`), and a test fails
when a check is added without one. A kind has one of four classes:

| class | meaning | state it puts a stage in |
|---|---|---|
| structural | the conflict itself (the append to a sealed file; the strict audit's order). Expected. Answered by the owner's choice, not by a check | none |
| void | the packet no longer describes the stage: it was edited, an input moved, the manifest changed | `void` |
| integrity | something reached or changed the store, the log, a lock or a rater's file outside the labelling CLI's path | `reversed` |
| progress | the stage has not ended, or the manifest has no lock line yet | `unfinished` |

A stage with no failing check `stands`. With several classes failing, `void` comes before
`reversed`, and `reversed` before `unfinished`.

**Reversal.** An option lists the checks it rests on and the integrity kinds that reverse it. A
failure reverses an option only if the option is declared for the stage and lists that kind; a
failure that no declared option rests on is reported under
`integrity_failures_no_declared_option_rests_on` and reverses nothing. Under C2-A nothing
checks the consensus order, so an order failure reverses no option: that is what choosing C2-A
gives up, and the dry run shows it. `void` reverses nothing either: the packet cannot say what
happened, and the stage's labels are not attested by it.

What a reversal then means is the option's `consequence`, with its source:

- C1-B's is `docs/R2-CONFLICTS.md`'s: the stage's labels are reported as unattested, with the
  report, and the sealed digest stays the one in the lock.
- C1-A's is the same sentence carried over, with no lock line to keep. It is a proposal until
  the owner's entry adopts it.
- C2-B's is written here, because `docs/R2-CONFLICTS.md` names only "choosing C2-C" as what
  reverses it: the stage's exit condition is not met and the entry says so with the report.
  Whether the consensus labels are then used, or every quantity on consensus gold is reported
  as not evaluated, is the owner's to write. This tooling does not choose, and the wording of
  `docs/PREREG-V2.md` for an adjudication that was not carried out is the registration's, not
  this file's to extend.

C1-C and C2-C are not implemented; a packet is refused under either.

## The consensus packet

`make r2-adjudication-packet` runs before the first consensus label, after `make
inter-rater-v2 RATER=<r2>` has written the adjudication manifest and it has its lock line.

| check | passes when |
|---|---|
| `stage_valid` | the manifest is an adjudication manifest of a registered one, blind, under the id `adjudication` (the stage packet's own rule) |
| `manifest_as_written` | the frames are in frame-id order without repeats, the file is not empty, and the bytes are the serialisation `scripts/inter_rater_v2.py` writes |
| `manifest_sealed` | the manifest has a line in `docs/FROZEN.sha256` for these bytes |
| `raters_complete_on_parent` | both raters have a primary record on every frame of the registered manifest; two ids, neither the consensus id |
| `issued_before_first_label` | the consensus store holds no record on this manifest |

The packet records the digest, record count and lock line of each rater's `primary.json` as
they are at that moment, the stage packet's digest, and the options given on the command line
as a declaration by the owner. It reads frame ids and file bytes, never an answer.

It does not check that the manifest is the set of frames the two raters disagree on. That
needs the answers compared, which only `scripts/inter_rater_v2.py` does. What it gives instead:
the two pass files' digests are in the packet, `make r2-stage-chain` fails
`raters_as_identified` if either file moves afterwards, and `make inter-rater-v2` on those
bytes writes the same manifest or it does not.

`ENTRY-SKELETON.md` lists what the decision entry has to state, with the digests known at that
point filled in and every line that is the owner's marked `OWNER`. It is not an entry: it has
no number, no date and no decision.

Order of work for the consensus pass under C2-B:

    make r2-adjudication-packet RATER=<r2> MANIFEST=V2-ADJUDICATE-153 OUT=<dir> C2=C2-B
    python3 scripts/human_labels_cli.py --rater adjudication --pass primary --frame-manifest data/membership/V2-ADJUDICATE-153.json
    python3 scripts/r2_audit.py --rater adjudication
    make r2-import-check PACKET=<dir>/packet.json COMPLETE=1 OUT=<dir>/import.json
    make r2-stage-chain DIR=<dir> OUT=<dir>/chain.json

For an extension stage under C1-B the first line is `make r2-stage-packet` as
`docs/R2-CONFLICTS.md` has it, and `make r2-stage-chain DIR=<dir> OPTION=C1-B` is run twice:
before the lock line is replaced (the lock reads `sealed_at_packet`) and after
(`resealed_to_the_file_now`). A line with any other digest fails
`lock_line_is_a_known_digest`.

## The chain

`make r2-stage-chain` does not trust a saved report. It runs the import check again and
compares: `report_reproduces` fails if the store, the log or an input moved after the report
was written, or if the report was edited. So a report committed with a decision entry can be
checked by anyone holding the stage directory and the checkout.

Limits, the same as `docs/R2-CONFLICTS.md`'s: the audit log is a hash chain, not a signature.
Someone who rewrites the pass file, the log, the packet and the report together is not caught,
and no program can tell who typed. The packets carry their own digest, which detects an edit
and not a replacement; the digest written into the decision entry is what pins a packet.

### Pins, the declaration, and what was not run

Three things the chain did not say before `docs/R2-ADJUDICATION-ADVERSARIAL.json` was written,
and says now. None changes what an existing check passes or fails, and
`docs/R2-ADJUDICATION-DRYRUN.json` is unchanged by them.

- **Pins.** `PIN_STAGE`, `PIN_ADJ` and `PIN_REPORT` give the chain the digests the entry holds.
  A packet that is not the one pinned, or is gone, is `K-PACKET-REPLACED` (class void: the
  directory attests nothing). A report that is not the one pinned is `K-REPORT-REPLACED`
  (integrity; it reverses an option that rests on the report). With no pin the chain prints a
  note that it cannot tell a packet or report from one issued again.
- **The declaration.** Options on the command line replace the adjudication packet's for that
  reading, as before. The chain now records where the declaration in force came from and, when
  the two differ, what the packet's own declaration would have reversed, and prints it.
- **Checks not run.** When nothing fails and a declared option rests on a check that did not
  run (the adjudication packet is not in the directory, or no complete report was saved), the
  check `declared_option_checks_ran` fails with kind `K-NOT-CHECKED` (class progress) and the
  stage is `unfinished`, not `stands`. Before, a consensus directory with its adjudication packet
  removed and C2-B given on the command line read `stands`.
- **A lock line removed.** A lock that named the pass file when the packet was issued and has no
  line for it now fails `lock_line_is_a_known_digest`. Before, only a line with a foreign digest
  did.

## The adversarial record

`docs/R2-ADJUDICATION-ADVERSARIAL.json`; `docs/R2-OWNER-PACKET.md` section 3 prints every case.
Both honest placeholder stages are finished, the digests an entry would hold are noted, and
each case then alters the directory or the store the way someone who wanted `stands`, or wanted
no option reversed, would. Each case is held to the line written for it in the script and
carries one of four outcomes; the record is written to show the misses, not only the catches.

- **Not caught without a pin.** Removing the adjudication packet after a rater's file changed;
  rewriting the packet's declaration with its digest recomputed; discarding the consensus pass
  and typing it again under packets and a report issued again; under C1-B, changing a sealed
  record, issuing the stage packet again over the changed file and replacing the lock line.
  Each of these reads `stands`, or reverses no option, when the chain is given no digest.
- **Caught with a pin.** The same four, with the digest the entry holds.
- **Masked by precedence.** Tampering together with a changed manifest reads `void`; the
  tampering is not named and no option is reported reversed. `void` is the stronger statement
  about the directory and the weaker one about what happened.
- **Caught.** A command-line option that would hide a reversal, a pass stopped short with no
  report, a lock line removed, a re-issued packet whose lock line was left alone, and a
  directory missing the packet its declared option rests on.

What follows is a constraint on the owner's procedure and not on the tooling: the digests go
into the entry (or a dated note the entry quotes) when the packet is issued. An entry written
after the stage, from whatever is in the directory then, pins nothing. Not tried: a forged log
chain with every file rewritten before any digest was recorded, and anything about who typed.
The record uses placeholder answers under made-up rater ids, a stand-in manifest, and reads no
label of the repository's store.

## Design arithmetic for R2-G1

`docs/R2-ADJUDICATION-DESIGN.json`, key `r2_g1_design`. The registration fixes the bar (AC1 at
or above 0.70 on ternary hand count and on active manipulation, point estimate, all frames of
`V2-R2-153`) and holds the first rater's labels as they stand. That makes the gate a function
of the second rater's answers alone, and three things about it can be worked out before any
exist. The file holds the figures; this section says what each block is and is not.

- `tolerance`: how many disagreeing frames the bar tolerates whatever the second rater
  answers: the largest count up to which every answer vector meets the bar, and the count from
  which none does. For manipulation it is exact, by enumeration. For hand count it is an outer
  bound and says so.
- `curves` and `separation`: the probability that the point estimate meets the bar when each
  frame differs with a given probability, under named models of which frames differ.
  Manipulation is exact integer arithmetic; hand count is a seeded simulation whose counts are
  integers compared in exact arithmetic, so the file is the same on any machine. `separation`
  reads off the grid where that probability is at least 0.95 and at most 0.05.
- `consensus_workload`: the expected number of frames the consensus pass would hold, as a
  range that assumes nothing about how the two tasks' disagreements overlap.

It is not a forecast. `docs/PREREG-V2.md` registers no directional prediction and this adds
none: no rate of disagreement is claimed to be likely. It reads the first rater's labels as
five category counts and no judge output. It was computed after the registration was frozen and
changes no threshold, statistic or sample size; a reader who thinks the bar is badly placed for
this sample has, in this file, what to argue from, and the bar stays where it is registered.
The second rater does not read it before or during labelling: it states the first rater's
category counts.

Not computed in that file: any model of why raters differ, M-V2's interval width, and tight
bounds for hand count. The next section's record holds the rest.

## Design arithmetic past the point estimate

`docs/R2-POWER-DESIGN.json`, written by `scripts/r2_power.py`. Same standing as the section
above: hypothetical second raters, the first rater's labels as category counts, no judge
output, no result file, no forecast, nothing changed in the registration. The file holds the
figures and `docs/R2-OWNER-PACKET.md` sections 4 and 5 tabulate them; this says what each block
is.

- `ternary_tolerance_exact`: the hand-count tolerance by enumeration of every answer vector. It
  reports the outer bounds of the earlier record beside the exact ones, so a reader sees whether
  the bound was loose.
- `interval_at_the_bar`: the registered interval (percentile bootstrap, the B and seed of
  `src/vernier/estimation/agreement_ci.py`, the same draws) on one hypothetical table per count
  of disagreeing frames, and which of the registration's sentences that table would get. The
  registration passes the gate on the point estimate and gives a pass whose interval reaches
  below 0.70 its own wording; this block says from how many disagreeing frames that wording
  applies. One table per count is not a distribution, and a band's edge is good to about a frame.
- `binary_interval_probability`: for manipulation, the probability of each sentence when frames
  differ at a given rate, under the earlier record's three models, with the bootstrap taken in
  its limit of infinitely many resamples. `p_fails` there is one minus the earlier record's
  `p_bar_met`, which `tests/test_r2_power.py` checks on a small case.
- `r2_g2_power`: the probability of the verdict *replicated* (over-call rate above under-call
  rate and two-sided Fisher exact p below 0.05) on a grid of over-call rates, under-call rates
  and reference margins, in exact integer arithmetic. The rates are a grid. The rates this
  repository measured against the first rater are deliberately not read and not on it, so the
  table cannot be mistaken for a prediction of the second rater's verdict. It also gives the
  probability of *replicated* when the two rates are equal, which is the test's false-positive
  rate in the registered direction.

The command refuses to write a float that lies within 1e-9 of the bar or on a rounding boundary,
so the committed file does not rest on a last digit. Not computed, and listed in the file: the
probability of each sentence for hand count, M-V2's interval width, any model of why raters
differ, and per-corpus intervals.

## The design arithmetic, derived a second time

`make check-r2-power` shows that `docs/R2-POWER-DESIGN.json` is what `scripts/r2_power.py`
writes. It does not show the script is right: the eleventh wave's verifier listed the missing
second derivation as its nonblocking item N6. `scripts/r2_power_rederive.py` is that
derivation. It imports nothing from `scripts/r2_power.py`, `scripts/r2_adjudication.py` or
`scripts/r2_conflicts.py`, reads the committed record, works each number out again by another
route, and writes `docs/R2-POWER-REDERIVATION.json`: per block the route, how many values were
compared (`values_compared`) and how many differ (`values_differing`), and each differing value
with both figures under `differing`. The command exits 1 if one differs. The counts are in the
file and are not repeated here.

| block | first derivation | second derivation | how the two are compared |
|---|---|---|---|
| category counts | `r2_adjudication.r1_counts` | counted from the first rater's primary file on the frames of `V2-R2-153`, as counts | equal |
| `ternary_tolerance_exact` | a derived range of the second rater's totals; exact fractions | the six flows between hand counts enumerated outright, up to the count at which a relaxation over the second rater's totals puts the bar out of reach for every larger count; a closed form for AC1 in integers | integers equal; printed decimals within half a unit of the last place of the exact value |
| `interval_at_the_bar`, tables and point estimates | largest remainder in integers | the tables rebuilt from the wording of the allocations; AC1 exact | as above |
| `interval_at_the_bar`, interval ends | the registered bootstrap, vectorised | manipulation: the exact bootstrap distribution (a binomial count of differing frames, a binomial split of the rest). Hand count: a second Monte Carlo, another generator and seed | each printed end inside a band around the same quantile; see below |
| `binary_interval_probability` | one trinomial in log-gamma floats; integer binomial weights | nested binomials in scipy with the failing resamples found by an integer inequality; exact fractions by a recurrence | within half a unit of the sixth place of the exact value |
| `r2_g2_power` | exact integers | scipy's hypergeometric and binomial distributions, in floats | within half a unit of the last printed place and 1e-9; integers equal |

**What the interval check can and cannot see.** The registered interval is a Monte Carlo
quantile; no other route gives its digits. The second derivation holds each end to a band: the
quantile level give or take five standard errors of the share of the registered resamples that
fall below a quantile. The file prints the widest band per task (`widest_band`) and the
furthest any printed end lies from the second route's own quantile. An end that is wrong by
less than the band passes. For that reason the command also runs the registered function
itself, `vernier.estimation.agreement_ci._percentile_ci_from_pairs`, on every table and
compares its ends with the printed digits (`registered_function_on_every_table`). That is the
definition applied again, not a second route: it shows the vectorised interval of
`scripts/r2_power.py` prints the registered function's digits on every table, where its test
checked two, and it would share an error of that function. It takes minutes, so
`make check-r2-power-rederive` carries its counts forward only while the three files it
depends on have the SHA-256 digests recorded with it, and fails otherwise.

**Sentences that turn on the resampling.** For each hypothetical table the second derivation
asks whether its whole band lies on one side of 0.70. Where it does, the sentence is confirmed
by the second route alone. Where the bar is inside the band, another seed could have given the
other sentence, and the row is counted under `sentences_that_turn_on_the_resampling`. This is
the measured form of the caution above that a band's edge is good to about a frame; it changes
no row of the first record.

**What it is not.** One program checked by another, both written by programs. No person has
checked either. It does not show that the models of how a second rater differs, the allocations
or the grid of rates are the right ones; they are the first record's and are checked as given.
It reads no second-rater label (none exists), no judge output and no result file, writes no
label and no verdict, and decides nothing. `tests/test_r2_power_rederive.py` checks each route
against an outright enumeration on a small case, and changes values of a copy of the first
record, one in each kind of place, to show each is reported where it was changed.

## The interval's digits, derived a second time

The section above ends on what its interval check cannot see: the digits of an interval end
were held to a band and to the registered function itself, which is the first route again, and
the band for the hand count was a second Monte Carlo. `scripts/r2_power_interval_rederive.py`
(`make r2-power-interval-rederive`) takes that one block, `interval_at_the_bar`, and writes
`docs/R2-POWER-INTERVAL-REDERIVATION.json`. It imports numpy for integer arrays, sorting
and one Fourier transform, and nothing of `numpy.random`, `scipy`, `vernier` or this
repository's scripts. Its counts are in the file and are not repeated here.

**What fixes the digits, and so what a second derivation of them can be.** A printed end is a
function of the table, the order its frames are laid out in, the seed, the number of
resamples, the generator's algorithm and the percentile rule. A route that shares none of the
last five cannot give the digits: it gives the law of the end over seeds, in which the printed
end is one draw. That is not a shortfall of effort; the digits are not a property of the
table. A route that shares the *specification* of all six and none of their code gives the
digits exactly. The record has one block of each kind and says which is which under
`identifiability`.

| block | route | how it is compared with the first record | what it shares with the first derivation |
|---|---|---|---|
| `replay` | numpy's `default_rng(seed).integers(0, n, size=n)` written out in Python integers from the published algorithms (SeedSequence's hash, PCG64's 128-bit step and XSL-RR output, the 32-bit halves low first, Lemire's bound); AC1 of each resample as a ratio of integers; the two order statistics at each end by exact comparison; the rule of `numpy.percentile` in fractions | a printed end, and a printed point estimate, is the exact value rounded to four places; the sentence and the runs of sentences are equal | the description of the generator, the layout of a table's frames cell by cell in sorted order, the percentile rule; no code |
| `law` | per table, the exact distribution of a resample's AC1: the n-fold convolution of one draw's contribution to the agreeing frames and the pooled counts, by a Fourier transform; an end's order statistics are binomial in the share of that distribution below a value. For manipulation also in whole numbers over the trinomial, compared with the transform | a printed end differs when it lies in a tail of the law over seeds smaller than `a_printed_end_differs_when_its_tail_over_seeds_is_below` | nothing but the table and the statistic: no stream, no seed |

**What the replay found.** `replay.values_compared` values, of which
`replay.compared.interval_ends` are interval ends; `replay.values_differing` differ and
`replay.differing` lists them. `replay.sha256_of_the_indices_as_little_endian_int64` is the
digest of the replayed stream, and `tests/test_r2_power_interval_rederive.py` holds it to the
digest of numpy's own stream. The first derivation reached the same digits through numpy's
generator and floats; the replay reaches them through neither. The test also runs the replay
wrong on purpose, once from the next seed and once with the generator serving the high half of
each 64-bit output first: both are draws from the same law, and both are reported as differing
at more than half of the interval ends while every point estimate agrees. And it changes
values of a copy of the first record, one in each kind of place, to show each is reported
where it was changed and nowhere else.

**What the law found, and what it cannot.** `law.interval_ends_outside` of the printed ends
lie outside the law. Per task, `smallest_tail_of_a_printed_end_over_seeds` is how far into a
tail the least likely printed end lies and `widest_band_of_an_end_over_seeds` how far another
seed moves an end. An end wrong by less than that width passes the law: the test shows one
printed unit passing the law and failing the replay. Conversely a generator or percentile rule
that were wrong and still drew from the bootstrap would pass the law and fail the replay.
The law replaces the hand count's Monte Carlo band of the section above with an exact one; it
does not make the digits identifiable without the stream.

**Sentences that turn on the seed.** For each table the law gives the probability, over
seeds, of the sentence the registered seed printed, as a pair of bounds (the interpolated end
lies between two neighbouring order statistics). A sentence is counted as settled when another
seed would change it with probability below one in a million, and otherwise listed under
`rows_that_turn_on_the_seed` with its bounds; `of_those_the_registered_seed_printed_the_less_likely_one`
counts the rows where the printed sentence is the less probable of the two. This is the
section above's `sentences_that_turn_on_the_resampling` with a probability in place of a band
that contains the bar; the two counts need not be equal, because a band of five standard
errors and a probability of one in a million are different lines. `docs/PREREG-V2.md` fixes
the function and its seed and not the order of the frames. Resamples are exchangeable in the
frames, so another order of the same table has the law of another seed, and each listed
probability is also the probability over orders: for a listed row the first record's sentence
belongs to its layout and its seed, and the real study's table, which comes in the labels'
order, could get the other. It changes no row of the first record and no figure of
`docs/R2-OWNER-PACKET.md`.

**What it is not.** Design arithmetic on hypothetical second raters, checked by a program. No
person has checked it. It reads `docs/R2-POWER-DESIGN.json` and nothing else, takes the first
rater's category counts from it as the section above checked them, writes no label and no
verdict, and decides nothing. It does not compute the probability of each sentence for the
hand count over a model of how raters differ, which the first record lists under
`not_computed`: the law here is over seeds on one table, not over tables. The record is one of
the `docs/*.json` files the registered-boundary gate scans; it holds no registered key and no
boolean.

## The dry run

`docs/R2-ADJUDICATION-DRYRUN.json`. The labelling CLI itself runs in a scratch directory with
its viewer, image fetch, keyboard and clock replaced; a stub types the same five keystrokes for
every frame under the ids `sim-r1`, `sim-r2` and `adjudication`. Each step records what was
expected and what was observed, as statuses and counts; no digest, frame id or answer is kept.

- **C1-B, extension stage.** Both placeholder raters finish `V2-R2-153`; the second's file gets
  a lock line; a packet for `V2-EXTRA-117`; a first session; the complete check failing
  mid-stage; the last session; the report; the chain before and after the lock line is replaced.
- **C2-B, consensus stage.** The adjudication packet refused before the manifest has its lock
  line and refused under C2-C; issued; the pass; the report; the chain.
- **Reversals.** A sealed record changed, a record appended outside the CLI, an event cut from
  the log, a lock line with a foreign digest (C1-B); two consensus records swapped, a rater's
  file changed after identification (C2-B); the manifest losing a frame (`void`); the same swap
  with C2-A declared (reversed, no option); a pass stopped short (`unfinished`).

What it is not. The adjudication manifest is a stand-in, the first six frames of `V2-R2-153` by
frame id: the two placeholder raters type the same keys, so they differ on no frame, and no
analysis produced it. The first rater's store is not read. `scripts/inter_rater_v2.py` is not
run. No person answered, and a step that passes here says the commands compose, not that a
labelling day will go as written. `make r2-rehearsal` remains the rehearsal of the runbook.

## What this does not do

- It does not decide C1 or C2, write a decision entry or a lock line, or change the CLI, the
  strict auditor, the freeze gate or `scripts/r2_conflicts.py`.
- It does not compare answers, identify disagreeing frames, or compute any agreement statistic
  on labels.
- It does not make `stands` a condition of the analysis: nothing stops
  `scripts/inter_rater_v2.py` from reading a store whose stage is `reversed`. That rests on the
  order of work, and on the owner's entry.
- It was never run with a person answering.
