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
holds the two committed records to what the commands write.

## Commands

| command | what it does |
|---|---|
| `make r2-adjudication-design` | Rewrites `docs/R2-ADJUDICATION-DESIGN.json`: the taxonomy and the design arithmetic of R2-G1. `make check-r2-adjudication-design` compares. |
| `make r2-adjudication-packet RATER=<r2> MANIFEST=V2-ADJUDICATE-153 OUT=<dir> [R1=caio] [C1=..] [C2=..]` | Before the consensus pass. Writes the stage packet and session sheet of `make r2-stage-packet`, `adjudication-packet.json` and `ENTRY-SKELETON.md`. Issued only if every check below passes; issued once per directory. |
| `make r2-stage-chain DIR=<dir> [OPTION=..] [OUT=<file>]` | Any time. Re-runs the import check for the directory's packet, checks the adjudication packet and a saved `import.json` against the checkout, and prints the stage's state. Exits zero only on `stands`. |
| `make r2-adjudication-dry-run` | Rewrites `docs/R2-ADJUDICATION-DRYRUN.json`. `make check-r2-adjudication-dry-run` compares. |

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

Not computed, and listed in the file: the bootstrap interval's behaviour near the bar, any model
of why raters differ, R2-G2's tests and M-V2's interval width, and tight bounds for hand count.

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
