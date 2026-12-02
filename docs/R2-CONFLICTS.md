# R2 conflicts C1 and C2: the owner's order of work

`docs/PREREG-V2.md` is the specification of the second-rater study and is frozen; nothing here
changes it. `docs/R2-RUNBOOK.md`, "Conflicts the rehearsal found", is where C1 and C2 are
stated. Both are open. This file and `scripts/r2_conflicts.py` decide neither: they give the
owner the commands that make each choice checkable, and the list of what the decision entry has
to say. Where this file and `docs/R2-RUNBOOK.md` disagree about the order of a labelling day,
that file wins.

No second-rater label exists at the time of writing, no extension label and no consensus label.
Nothing below is a result. Every command below was run only on placeholder records typed by a
stub into a temporary directory (`tests/test_r2_conflicts.py`), and read-only on the first
rater's committed store.

`docs/R2-ADJUDICATION.md` builds on this file: each check below classified, what a failure
means for each option, a packet for the consensus pass, and one command for a stage's state.

It needs a `docs/DECISIONS.md` entry when it is merged. None is written on the worker branch,
because entry numbers are assigned at integration. None of its commands is part of
`make validate`.

## What a label is, and what this tooling will not make

A label is what a person typed into `scripts/human_labels_cli.py` while looking at a frame.
`docs/PREREG-V2.md` fixes that tool for every stage, the consensus pass included. So:

- There is no second way to enter an answer. The packet is not a labelling form, the session
  sheet has no answer column, and nothing here writes under `data/labels/`.
- A judge's output, a model's output, or a record copied from anywhere cannot be brought in as
  a label. `make r2-import-check` fails any record added since the packet that has no
  `label_recorded` event in the CLI's hash-chained log; the CLI refuses a rater id that names a
  model, and a packet is refused for one too.
- Nothing here compares one answer with another. Agreement between raters, and between a
  rater's primary and retest labels, is computed by `scripts/inter_rater_v2.py` and nowhere
  else, after the stage's audit.

What it cannot do: the log is a hash chain, not a signature. Someone who rewrites the pass file
and the log together is not caught, and no program can tell who was at the keyboard. Those
rest on `data/labels/<rater>/SESSION-NOTES.md`.

## The four commands

| command | when | what it does |
|---|---|---|
| `make r2-conflicts-status` | any time | Which rater's pass file is named in which lock, how many records each has on each registered manifest, whether an adjudication manifest is on disk. Says whether C1 is reached for a rater now. |
| `make r2-stage-packet RATER=<id> MANIFEST=<stem> OUT=<dir>` | before the first session of a stage | Writes `<dir>/packet.json` and `<dir>/SESSION-SHEET.md`. The packet records the digests of the rubric, the registration, the manifest and the labelling path; the digest of this rater's seeded order (the one `make r2-preflight` reports); and the rater's store as it is: each pass file's size, digest and record count, the audit log's length and last hash, and the lock lines naming the rater's files. It holds no answer and no frame id. It is issued once: a second packet for the same directory is refused. |
| `make r2-import-check PACKET=<dir>/packet.json [COMPLETE=1] [OUT=<file>]` | after every session, and at the end of the stage with `COMPLETE=1` | Holds the store to the packet. Checks below. Exits non-zero on any failure. |
| `make r2-consistency RATER=<id> [GAP_DAYS=7] [OUT=<file>]` | at the end of a stage | One rater's files against each other: one rater id and pass per file, one rubric revision, no frame twice in a pass, file order is time order, rubric rule 12, the registered manifests not interleaved in `primary.json`, each retest label has a primary label and comes after it, and with `GAP_DAYS` how many retest labels are closer to their primary than that. It reads answers only to apply rule 12 and reports the same bytes for two stores that differ only in their answers. |

`OUT` is refused under `data/labels/`: a JSON file there matches the freeze pattern. Keep
packets and reports beside the session notes' directory, not in it, or outside the checkout.

The checks of `make r2-import-check`:

| check | passes when |
|---|---|
| `packet_intact` | the packet's own digest matches its content |
| `inputs_unchanged`, `stage_still_valid` | the rubric, the registration, the manifest and the labelling path are the bytes the packet saw; the rater id and the manifest still make a stage the registration has |
| `grew_only` | the stage's pass file begins, byte for byte, with the file the packet saw, and continues with further records; no other pass file changed. This is the C1 check |
| `added_records` | each record added since the packet carries this rater, this pass and the CLI's rubric revision, is on a frame of the packet's manifest, repeats no frame, is not timestamped before the record ahead of it, and keeps rubric rule 12 |
| `seeded_order` | the labels on the packet's manifest are the first labels of the order seeded for that manifest, in order. For the consensus pass that is the adjudication manifest. This is the C2 check. Not applicable to a retest, which is offered by eligibility |
| `log_extends_packet` | the audit log's chain verifies and still begins with the events the packet saw |
| `added_records_attested` | each added record has exactly one `label_recorded` event since the packet, on this manifest, at its seeded position, with the record's time and duration, after a `frame_presented`; the events are the added records in file order; the pass file is the bytes the last event saw |
| `sessions_on_packet_stage` | every session since the packet ran this stage on the packet's manifest bytes and CLI, and none used `--accept-store-drift` |
| `complete` | with `COMPLETE=1`: every frame of the manifest is labelled |

The session sheet is the operator's. Its rows are the stage's seeded order; a row carries a
token and blank cells for the session it fell in, a second showing, an image that did not open,
and the time at which the rater reported something. It has no cell for an answer. The CLI
prints at the start of a session how many frames are labelled, and the rows go on from there,
so the operator can mark a row without seeing the frame. It is optional and is not read by any
command.

## C1: a sealed pass file is the file the next stage appends to

`make r2-conflicts-status` lists under `C1_reaches` every rater whose `primary.json` is in a
lock now. The first rater's is, and has been since before the second registration. A second
rater's is not until `data/labels/<r2>/` is committed and `check_frozen.py --write` is run.

What the owner chooses between, per rater. The first two are the runbook's; the third is listed
so that it is ruled out in writing.

- **C1-A. Seal a rater's pass file only after that rater's last stage.** Available for the
  second rater only. At the end of `V2-R2-153` the stage export and the audit log are committed
  by name and `primary.json` is not. Until the second stage ends the first stage's labels are
  in no commit; `make r2-import-check` on the first stage's packet, with `OUT`, is what
  records their digest in the meantime.
- **C1-B. Re-seal a file that only grew, as a dated entry holding the earlier digest.** The
  only route by which the first rater's extension labels land in the registered file. It
  replaces a lock line, which `check_frozen.py --write` will not do and
  `check_frozen.py --base` refuses, so the entry has to say how the push that carries it is
  let through.
- **C1-C. A separate pass file or rater id for the extension.** Departs from
  `docs/PREREG-V2.md`, which fixes the tool and both commands. Not implemented.

Not running Stage 2 at all is also open, and `docs/PREREG-V2.md` already words it: the
confirmatory margin is then reported as not run.

Order of work for a stage that C1 reaches (the first rater on `V2-EXTRA-117` under C1-B):

    make r2-conflicts-status
    make r2-verify-inputs
    make r2-preflight RATER=<id> MANIFEST=V2-EXTRA-117
    make r2-stage-packet RATER=<id> MANIFEST=V2-EXTRA-117 OUT=<dir>

Write the decision entry now, before the first label, with the packet's digest in it. From the
first label on, `make check-frozen` fails on the pass file; that is the conflict, expected, and
not waived by anything here. Then sessions as `docs/R2-RUNBOOK.md` has them, and after each:

    make r2-audit RATER=<id>
    make r2-import-check PACKET=<dir>/packet.json

For the first rater `make r2-audit RATER=<id>` cannot exit zero under `--strict` either: the
labels that predate the audit log are reported unattested, as `docs/R2-TOOLING.md` records.
`make r2-import-check` covers what was added since the packet and says nothing about what was
there before it, except that it has not changed.

At the end of the stage:

    make r2-import-check PACKET=<dir>/packet.json COMPLETE=1 OUT=<dir>/import.json
    make r2-consistency RATER=<id> OUT=<dir>/consistency.json
    make check-label-rules

`make r2-import-check` prints the file, the sealed digest, the digest now, and the record
counts before and after. It writes no lock line. Replacing the line in each lock that names the
file (`docs/FROZEN.sha256`, and `release/FROZEN-INPUTS.sha256` with its own builder,
`docs/RELEASE.md`) is the owner's edit, in the commit that carries the entry.

What the decision entry for C1 has to say:

- which option, per rater, and that it was decided before the first label of the stage;
- for C1-B: the file, the digest sealed, the digest after, the records before and after, the
  manifest, the packet's digest, and that `grew_only` and `added_records_attested` passed;
- for C1-B: how the push answers `check_frozen.py --base`, and that the lock line was replaced
  by hand and by whom;
- which generated artifacts read the file. Every analysis that loads the first rater's
  `primary.json` whole will see the extension records. This branch did not measure which
  committed artifacts stop regenerating; an earlier branch's measurement was not merged
  (`docs/DECISIONS.md`, D161), and `make check-deterministic` on a scratch copy is the way to
  find out before the first label, not after.

What would reverse it: a `grew_only` or `added_records_attested` failure at the end of the
stage. The stage's labels are then reported as unattested, with the report, and the sealed
digest stays the one in the lock.

## C2: the strict audit cannot pass the consensus store

`make r2-audit RATER=adjudication` holds a rater's primary labels on a registered manifest's
frames to the order seeded for the registered manifest. The consensus pass shows a subset of
those frames in the order seeded for its own manifest, so `presentation_order` warns and
`--strict` fails. `tests/test_r2_conflicts.py` reproduces that on a stand-in manifest and
shows `make r2-import-check` passing the same store.

What the owner chooses between:

- **C2-A. Leave the auditor; run it without `--strict`** and record `presentation_order` as the
  one check not passing. This is the runbook as it stands. Nothing then checks the order the
  consensus frames were shown in, and `make r2-audit-export` cannot write the stage's export.
- **C2-B. Leave the auditor; make `make r2-import-check ... COMPLETE=1` the consensus stage's
  exit condition beside the non-strict audit.** Two commands with two meanings of the order
  check. The report written with `OUT` is what pins the end of the stage.
- **C2-C. Change `scripts/r2_audit.py`** so the consensus id is held to its own manifest's
  order. It changes what `--strict` means for one id; `make r2-rehearsal` has to be retaken and
  the runbook's section rewritten in the same change.

Order of work for the consensus pass under C2-B, after `make inter-rater-v2 RATER=<r2>` has
written the adjudication manifest and it has its line in `docs/FROZEN.sha256`:

    make r2-stage-packet RATER=adjudication MANIFEST=V2-ADJUDICATE-153 OUT=<dir>
    python3 scripts/human_labels_cli.py --rater adjudication --pass primary --frame-manifest data/membership/V2-ADJUDICATE-153.json
    python3 scripts/r2_audit.py --rater adjudication
    make r2-import-check PACKET=<dir>/packet.json COMPLETE=1 OUT=<dir>/import.json

A packet is refused for an adjudication manifest under any id but `adjudication`, for the
consensus id on a registered manifest, for a manifest that carries a label field, and for one
whose frames are not records of the registered manifest it is named after. The consensus pass
is not blind to the raters' own labels and `docs/PREREG-V2.md` does not claim it is; the packet
changes nothing about that. Neither rater opens a judge's label for a disagreeing frame before
`complete` passes.

What the decision entry for C2 has to say: which option; for C2-B or C2-C, that the order
checked is the one seeded for the adjudication manifest on disk and that every session ran on
those bytes (`sessions_on_packet_stage`); and what pins the end of the stage.

What would reverse C2-B: choosing C2-C, at which point the strict audit is the exit condition
again and this check is redundant for the consensus stage.

## Reading the first rater's store today

`make r2-consistency RATER=<first rater> GAP_DAYS=7` exits non-zero on the committed store:
`retest_has_primary`, `retest_after_primary` and `retest_gap` fail and every other check
passes (`tests/test_r2_conflicts.py` holds that). The gap is the one `docs/DECISIONS.md` D076
published: the blind re-label ran the same day, not seven days later. `retest_has_primary` is
the state `docs/R2-TOOLING.md` describes, retest labels drawn from `R100` with no primary
label. This branch did not trace `retest_after_primary` to its session; the command prints the
count. The command describes a store and is not a gate. Those labels are sealed and nothing is to be edited in response.

## What this does not do

- It does not decide C1 or C2, write a decision entry, or change a lock, the CLI, the strict
  auditor or the freeze gate.
- It does not check the clock, the viewer, who typed, or what else was on the screen.
- It does not cover the stage a packet was not issued for. A packet issued after the first
  label of a stage treats that label as part of what was there before.
- It is not run by the analysis script. Nothing stops an unchecked store from being analysed
  except the order of work.
- It was never run with a person answering.
