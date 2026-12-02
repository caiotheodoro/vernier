# Running the blind second-rater pass: the operator's runbook

`docs/PREREG-V2.md` is the specification of the second-rater study and is frozen.
`docs/R2-TOOLING.md` says what the labelling CLI and the auditor check. This file is the order
to do things in on the day, and what to do when one of them goes wrong. It registers nothing:
no hypothesis, no threshold, no change to which frames are labelled, by whom, or in what order.
Where this file and `docs/PREREG-V2.md` disagree, that file wins and this one is the bug.

No second-rater label exists at the time of writing. Nothing below is a result, and no command
below was run with a person answering. What was run is said under "What was exercised".

It needs a `docs/DECISIONS.md` entry when it is merged. None is written on the worker branch,
because entry numbers are assigned at integration.

## Who does what

- **The operator** prepares the machine, runs the dry run, starts each session, keeps the
  session notes, and runs the audit. The operator may be the first rater. The operator does not
  sit where the frames or the answers can be seen during a session, and does not discuss a
  frame with the rater until adjudication.
- **The rater** (`R2`) reads `docs/RUBRIC.md`, then labels. `docs/R2-RATER-SHEET.md` is the one
  page of tool mechanics for them; see "The rater sheet is a decision" below before handing it
  over.

Pick the rater id once, before the dry run. It becomes a directory name and the seed of the
presentation order, so changing it part-way gives a different order and a second store. It must
be a plain name that names no model.

## The package

| piece | what it is |
|---|---|
| `make r2-verify-inputs` | `sha256sum -c docs/R2-INPUTS.sha256`: the rubric, the second registration and both manifests are the frozen bytes. Needs no Python. |
| `make r2-preflight RATER=<r2>` | the dry run, `scripts/r2_preflight.py`. Shows no frame, asks no question, writes no label. |
| `docs/R2-RATER-SHEET.md` | what the rater needs to know about the tool, and nothing about what to answer. |
| `scripts/human_labels_cli.py --frame-manifest` | the labelling session. Unchanged by this package. |
| `make r2-audit RATER=<r2>` | the strict audit, any time, read-only. |
| `make r2-audit-export RATER=<r2> STAGE=<name>` | the strict audit written once to `data/labels/<r2>/audit_export.<STAGE>.json`. |
| `make r2-rehearsal` | `scripts/r2_rehearsal.py`: every command above and every failure mode it can provoke, in a scratch checkout with nobody answering. Writes `docs/R2-REHEARSAL.{json,md}` and no label. |
| this file | order of work, session notes, failure modes. |

## Before the rater arrives

Run these from the repository root, on the machine the rater will label on, on a clean checkout
of the commit you intend to label from.

    make r2-verify-inputs
    make r2-preflight RATER=<r2> IMAGES=1

`make r2-preflight` exits non-zero on any failure and on any warning. Its checks:

| check | passes when |
|---|---|
| `prereg_v2_hash`, `manifest_hashes`, `manifests_blind`, `manifests_from_frozen_pools`, `labelling_path_blind` | the auditor's frozen-input and blinding checks (`docs/R2-TOOLING.md`) |
| `frozen_lock`, `release_frozen_lock` | both freeze locks of `make check-frozen` hold |
| `rubric_revision` | `docs/RUBRIC.md` carries the revision the CLI stamps on every label |
| `tooling_committed` (warn) | the labelling path, the rubric, the registration and the manifests have no uncommitted change |
| `rater_id` | the id is a plain name, names no model, is not the first rater on the manifest the first rater already labelled, and is not the adjudication id on a registered manifest |
| `image_viewer` (warn) | `open` or `xdg-open` is on `PATH` |
| `scratch_writable` | the temporary directory the CLI writes each frame to is writable |
| `existing_store:*` | only when `data/labels/<r2>/` already exists: the auditor's store checks, so a resume starts from a store that verifies |
| `cli_rehearsal` | the real CLI passes its start-up gates and runs one session with `--stop-after 0` on a scratch copy of the store, writing a `session_start` and a `session_end` to a scratch audit log and nothing else |
| `real_store_untouched` | `data/labels/<r2>/` is byte-identical before and after, or still does not exist |
| `frame_images` | with `IMAGES=1`: every frame of the manifest resolves to JPEG bytes. Without it the check reads `not_applicable`, not `pass` |

`IMAGES=1` reads the evaluation parquets, which are downloaded on first use and cached. Run it
once before the session so the download does not happen with the rater waiting. It decodes
nothing to the screen.

`python3 scripts/r2_preflight.py --rater <r2> --out <path>` writes the record as JSON: the
commit, the SHA-256 of the CLI and the rubric, a digest of this rater's presentation order, and
the checks. It holds no frame id and no answer, and refuses a path under `data/labels/`.

The dry run does not rehearse the prompts. There is no practice mode: a practice answer on a
study frame is an exposure before the pass, and the tool has no frames set aside for practice.
The rater's first frame is a study frame.

## Blinding, which no command checks

Go through this with the rater and write the answers in the session notes. A "no" to any of the
first five is not a reason to hide it; it is a limitation to report.

1. The rater has not seen the first rater's labels, in the repository or anywhere else.
2. The rater has not seen any judge output, the Space, the paper, `docs/WRITEUP.md` or
   `docs/blog-vernier.md`.
3. The rater has read `docs/RUBRIC.md`, the revision the dry run reported.
4. The rater has not been told what the first rater or a judge answered on any frame, or how
   often either says yes.
5. The rater has not been told what result the project expects or hopes for. None is
   registered.
6. Whether the rater is a co-author or otherwise connected to the project.
7. Give the rater the rubric as a file or a printout, not the repository. A checkout holds the
   first rater's labels, every judge output and every result.
8. On the labelling machine, close the editor, the browser and any file manager showing
   `data/` or `space/`. The CLI itself opens nothing but the manifest and the rater's own store.

## A session

    python3 scripts/human_labels_cli.py --rater <r2> --pass primary --frame-manifest data/membership/V2-R2-153.json

Add `--stop-after N` to end cleanly after `N` labels. The CLI prints how many frames are
labelled and pending, then for each frame opens the image, prints the frame id and its sample
name, and asks five things in a fixed order. Ctrl-C at any prompt ends the session; labels
already written stay, the frame on screen is offered again next time, and the audit log records
that it was shown twice.

After every session, with the rater away from the screen:

    make r2-audit RATER=<r2>

It must exit zero before the next session starts. It prints counts, times and hashes and no
answer.

Commit `data/labels/<r2>/` only at the end of a stage (below). `scripts/check_frozen.py` seals
every tracked `data/labels/*/*.json`; a pass file committed half-way and then extended is a
frozen file that changed.

## Session notes

Keep `data/labels/<r2>/SESSION-NOTES.md`, written by the operator, one entry per session. It is
Markdown, so the freeze gate does not seal it. It holds no answer and no opinion about a frame.

- date, start and end by the wall clock, and the machine's clock checked against another clock;
- the commit, and that `make r2-preflight` passed on it;
- viewer and screen used; anything about the room that changed between sessions;
- the blinding answers above, at the first session; any change to them later;
- every interruption, error, and waiver (`--accept-store-drift`), with the time;
- anything the rater reported: a mistyped answer, a frame that did not open, a frame that
  looked like the one before. Record the time and that it was reported. Do not record which
  answer was intended, and do not edit the label file.

## Finishing a stage

A stage is one rater finishing one pass over one manifest. In order:

    make check-label-rules
    make r2-audit-export RATER=<r2> STAGE=V2-R2-153.primary
    git add data/labels/<r2>/
    python3 scripts/check_frozen.py --write
    make check-frozen
    git add docs/FROZEN.sha256 && git commit

`make r2-audit-export` refuses to overwrite an export, and exits non-zero on any failure or
warning. `check_frozen.py --write` adds a line for each new tracked JSON file under
`data/labels/` and never replaces one. The release lock, `release/FROZEN-INPUTS.sha256`, is a
second list with its own builder (`docs/RELEASE.md`).

The audit log is not sealed by a file hash, because it keeps growing: the same rater's retest
pass and the extension manifest append to it. The export is what pins it. It records how many
events the log held and the hash of the last one, and a later stage checks the log still begins
with them:

    make r2-audit-export RATER=<r2> STAGE=V2-EXTRA-117.primary PRIOR=data/labels/<r2>/audit_export.V2-R2-153.primary.json

Only then:

    make inter-rater-v2 RATER=<r2>

Without `RATER` that target exits with a usage error, as it always did; with it, it passes
`--r1 caio --r2 <r2>` to the script.

`scripts/inter_rater_v2.py` does not require the audit to have passed (`docs/R2-TOOLING.md`
records that gap). Running the audit first is this runbook's rule, not the script's.

Run before either rater has finished `V2-R2-153`, the analysis exits 0, reports R2-G1 as
`not_evaluated`, and compares nothing: its report gives how many frames each rater has
labelled, names no frame, counts no difference and writes no adjudication manifest
(`disagreements.identification` reads `withheld_until_R2_G1_is_evaluated`; D144). The same
holds for `V2-EXTRA-117` until both raters have finished it
(`withheld_until_both_raters_finish_the_manifest`). It is still not a step of this order of
work: run it after the audit.

## Adjudication

`make inter-rater-v2 RATER=<r2>` computes R2-G1, writes the disagreeing frames as
`data/membership/V2-ADJUDICATE-*.json`, and withholds every judge-against-human quantity until
adjudication is complete or declared skipped. A manifest's disagreeing frames are written only
once R2-G1 is evaluated and both raters have finished that manifest, so the file it writes is
the adjudication manifest and not a part of it. Both raters then label that manifest together,
through the same CLI, under the rater id `adjudication`:

    python3 scripts/human_labels_cli.py --rater adjudication --pass primary --frame-manifest data/membership/V2-ADJUDICATE-153.json
    make r2-audit RATER=adjudication

Neither rater opens a judge's label for a disagreeing frame before this is finished. The
adjudication manifests are tracked JSON under `data/membership/` and need their own lines in
`docs/FROZEN.sha256`. The dry run covers the two registered manifests only; it has no mode for
an adjudication manifest, whose bytes are not known until R2-G1 has run.

## Failure modes

"Stops" means the CLI exits with status 2 before a frame is shown and writes nothing.

| what happens | what the tooling does | what to do |
|---|---|---|
| A registered manifest's bytes changed | `make r2-verify-inputs`, the dry run and the CLI all stop | `git status`, `git checkout` the file. Never label from a changed manifest. |
| `docs/RUBRIC.md` or `docs/PREREG-V2.md` changed | `make r2-verify-inputs` and `frozen_lock` fail; the CLI itself does not check the rubric | Restore the file. If the rater read a changed rubric, that is a deviation: decision entry. |
| The rater id names a model, or is a path | stops | Pick a plain name. |
| The first rater's id is used on `V2-R2-153` | the dry run fails `rater_id`; **the CLI does not refuse** | Do not start. The first rater does not relabel those frames. |
| The rater id changes between sessions | nothing: a second store with a different order starts from zero | Stop at once. Both stores stay on disk and in the notes; which one is analysed is a decision entry. Frames in the second store were seen twice. |
| The manifest changed between two sessions of one pass | stops, not waivable | Restore the manifest. |
| The pass file was edited, replaced or reordered outside the CLI | stops; `--accept-store-drift` continues and logs both hashes | Find out what changed with `make r2-audit` and `git diff` before deciding. A waiver is on the record; say why in the notes. |
| The audit log was edited, truncated or deleted | edited, or cut inside a line: stops, not waivable. Whole events removed from the end: the chain of what is left still verifies. If a `label_recorded` went with them the CLI stops on store drift, which `--accept-store-drift` waives, and the audit reports that label unattested; if only a `session_end` went, **neither the CLI nor the audit notices**, unless the audit is given an export taken before the cut (`--prior-export`, `PRIOR=`), which then fails `log_extends_prior_export`. Deleted: the CLI starts a new log, and the audit then reports every earlier label as unattested | Restore the log from a backup or the last commit. If it cannot be restored, the pass is unattested and is reported that way. Take an export at the end of every stage: it is the only thing that pins the end of the log. |
| The process is killed between writing a label and logging it | the next start stops with a store-drift message: the label is in the file, its `label_recorded` event is not | Continue with `--accept-store-drift`. The audit will show one unattested label; `make r2-audit` then fails under `--strict`, and that is recorded, not repaired. |
| Ctrl-C with a frame on screen | `session_end: interrupted`; the frame is offered again; the export lists it under `presented_more_than_once` | Nothing. The second look is on the record. Its recorded seconds cover the last showing only. |
| No image viewer on `PATH` | the dry run warns; the CLI prints the scratch file's path for each frame | Open the path by hand each frame, or fix the viewer before starting. |
| The viewer keeps showing the previous frame | **nothing detects this.** Every frame is written to the same scratch path and the viewer is asked to open it again | Close the viewer window after each frame so the next one opens fresh. If the rater says two frames in a row looked the same, stop and note the time. |
| An image cannot be fetched (network, cache, parquet) | the CLI raises; `session_end: error:<type>`; `frame_presented` is not written, because the fetch comes first | Run `make r2-preflight RATER=<r2> IMAGES=1` to see whether it is one frame or all. Resume when it passes. |
| The rater mistypes an answer and submits | nothing: the label stands. There is no edit path in the CLI | Note the time and that it was reported. Do not edit the file. What to do about it is not registered; it is a decision entry made before the analysis is run. |
| A `0` hands answer with manipulation `y` | the CLI re-asks both, without choosing | Nothing. |
| The disk fills or the machine dies mid-write | the pass file is replaced by rename, so it is the old file or the new one, never a truncated one | Resume. If the CLI stops on store drift, see the row above. |
| The machine's clock is wrong, or changes | **nothing detects a wrong clock.** A clock that goes backwards fails `store_records` (labels out of time order) | Check the clock before each session and note it. The retest gap of `--min-separation-days` rests on it. |
| A retest is started too early | frames younger than the gap are withheld; the session ends `none_eligible` | Come back later. |
| A session is run on the wrong manifest | it runs: the extension manifest is a registered manifest too | Stop. The labels stay. Stage 2 is optional as a whole and has a stopping rule; say in the decision entry what was labelled and when. |
| `data/labels/<r2>/` is committed mid-pass and frozen | `make check-frozen` fails at the next label | Do not commit before the stage ends. If it happened, the lock line is a recorded deviation, not a line to rewrite quietly. |
| A file is written into `data/labels/<r2>/` as `*.json` by something else | once tracked, `check_frozen.py` wants a line for it | Keep notes as Markdown. The dry run refuses to write there. |
| Someone runs the analysis before the stage's audit | it runs | Run the audit, then re-run. The analysis is deterministic on the same stores. |
| Someone runs the analysis before a rater has finished the manifest | it exits 0 with R2-G1 `not_evaluated`; the report holds each rater's count of labelled frames and nothing either of them answered; no adjudication manifest is written (D144) | Note that it was run and when. Nothing about the raters' agreement was shown. |
| A `V2-ADJUDICATE-*.json` is on disk for a manifest a rater has not finished | the analysis exits 2 and names the file; it does not read, rewrite or remove it. No run of the script as it is now writes one in that state: it is left from the script as it was before D144, or put there by hand | Do not open it and do not start a consensus session on it. Note where it came from, remove it, re-run. |
| The operator sees an answer | nothing detects this | Note it. The operator's later adjudication is already not blind to the raters' labels; an operator who is not the first rater should not adjudicate. |
| The rater opens the repository, the Space or the paper during the pass | nothing detects this | Stop, note what was seen and when. The labels before and after are reported separately if the decision entry says so; they are not discarded silently. |
| The rater stops before the manifest is complete | the store holds a prefix of the seeded order; the analysis does not compute R2-G1 on a partial pass | Report the count reached. The registration does not allow a smaller sample to be substituted. |

## Conflicts the rehearsal found

`make r2-rehearsal` runs this file's commands in order. Three of them did not end the way this
file's order of work needs. C1 and C2 are open and are not repaired here; C3 was closed by
D144 and is kept below as what was found and what changed. For the two that are open: each repair changes what is sealed or what
the strict audit means, which is a
`docs/DECISIONS.md` entry made by the owner before the stage it affects.
`docs/R2-REHEARSAL.md` reports each as `open_conflict`, and the rehearsal fails the day one
starts passing without this section being rewritten.

**C1. A pass file sealed at the end of one stage is the file the next stage appends to.** The
CLI keeps one `primary.json` per rater, whatever the manifest. "Finishing a stage" seals it in
`docs/FROZEN.sha256`. The same rater's first label on `V2-EXTRA-117` then changes a sealed
file, `make check-frozen` fails from that label on, and `check_frozen.py --write` will not
replace the line. It bites twice: the second rater's extension stage after a sealed first stage,
and the first rater's extension stage at all, because `data/labels/caio/primary.json` has been
sealed since before the second registration. A retest is not affected; it has its own file.
Until there is a decision, do not start a stage on `V2-EXTRA-117`. The choices the tooling
leaves open are the owner's: seal a rater's pass file only after that rater's last stage and
let the stage exports carry the intermediate state; or record each extension as a dated
re-sealing of a file that only grew, with the earlier digest kept in the entry.

**C2. `make r2-audit RATER=adjudication` cannot exit zero.** The strict audit checks that a
rater's primary labels on a registered manifest's frames are a prefix of that rater's seeded
order for the registered manifest. The consensus pass labels a subset of those frames in the
order seeded for its own manifest, so `presentation_order` warns and `--strict` fails. The
other checks on that store pass in the rehearsal. Until the auditor is changed by a decision
entry, run `python3 scripts/r2_audit.py --rater adjudication` without `--strict`, and record
that `presentation_order` is the only check not passing.

**What each choice needs (C1 and C2).** `docs/R2-DECISIONS.md` (`make r2-decisions`, checked by
`make check-r2-decisions` in `make validate`) lists the options the tooling leaves open for
each, what each needs, what it costs, and the controls that were run for it in a scratch
directory with nobody answering. It decides neither, and nothing in it changes the order of
work above. It adds read-only commands that a decision entry may or may not adopt:

    make r2-decisions-status
    make r2-reseal-check RATER=<id>
    make r2-adjudication-preflight RATER=<r2>
    make r2-adjudication-audit REQUIRE_COMPLETE=1
    make r2-estimate
    make r2-notes-template RATER=<id>

`make r2-reseal-check` reports whether a sealed pass file only grew, on the frames of one
manifest, and prints the lock lines a re-sealing would replace; it replaces none.
`make r2-adjudication-preflight` checks, before a consensus session, that the adjudication
manifest is blind, lies inside its registered manifest, has its lock line, and was written
after both raters finished. `make r2-adjudication-audit` runs the strict auditor unchanged,
sets `presentation_order` aside, and holds the consensus store to the order seeded for its own
manifest. Until a decision entry names it, the instruction under C2 stands as written.
`make r2-notes-template` prints one entry for the session notes with the blinding questions of
this file left unanswered; it reads the questions from this file.

**C3 (closed, D144). Run before the second rater had finished, the analysis already named the
disagreeing frames.** `docs/PREREG-V2.md` computes R2-G1 first, over the whole manifest, and
says that is what identifies the disagreeing frames. Until D144 `scripts/inter_rater_v2.py`
reported R2-G1 as `not_evaluated` while the second rater's pass was incomplete, and withheld
R2-G2 and M-V2, but the same run listed every frame the two stores already differed on in its
report and wrote them as `data/membership/V2-ADJUDICATE-153.json`. Whoever ran it mid-pass
learned which frames differed while the second rater was still labelling, and the file was not
the adjudication manifest: the run after the pass was complete wrote a longer one over it, and
a consensus session started on the first was refused on the second, waiver or not. The
extension had the same fault, found by reading the source rather than by the rehearsal: with
the first stage complete, a partly labelled `V2-EXTRA-117` had its differing frames listed and
written, and an agreement table over a partial extension was put under R2-G1.

What changed (D144), before any second-rater label existed: the script compares the two
raters' answers on a manifest only once R2-G1 is evaluated and both raters have finished that
manifest. Before that its report is a function of which frames each rater has labelled and of
nothing either of them answered; `tests/test_inter_rater_v2_blinding.py` holds it to that by
running stores that differ only in their answers and requiring the same bytes. An adjudication
manifest found on disk in that state makes the run exit 2. No registered quantity, threshold or
estimator changed: what a complete run computes and writes is what it computed and wrote
before, apart from the descriptive table over all 270 frames, which is now computed only when
all 270 are dual-labelled.

What it does not do. It does not turn an early run into a step of this order of work, it does not
require the audit, and it cannot stop a person from opening two stores and comparing them by
hand. The count of frames each rater has labelled is still reported mid-pass.

## What this package cannot do

- It cannot check that the rater is a person, is one person, or is blind. Those rest on the
  notes.
- It cannot check the clock, the viewer, or what else was on the screen.
- The CLI prints each frame's sample name next to its id, so the rater can tell which corpus a
  frame is from. The registration does not ask for corpus blinding and the frames usually show
  it anyway; it is stated here so nobody claims it.
- The dry run exercises the CLI's start-up and shut-down, not its prompts with a person
  answering. The first real frame is the first time the whole loop runs on that machine.
- The audit is not required by the analysis script. Nothing stops an unaudited store from being
  analysed except this file.

## What was exercised

`tests/test_r2_preflight.py` runs the dry run against a temporary copy of the frozen inputs:
fresh rater, resumed store, each refused rater id, a changed manifest, and the refusal to write
under `data/labels/`. Where a test needs an existing store it uses the stub of
`tests/test_r2_audit.py`: fixed answers typed into a temporary directory under a made-up rater
id. Those are test fixtures, not labels, and nothing is written under `data/labels/`.

`make r2-rehearsal` (`scripts/r2_rehearsal.py`) goes further than the tests and is part of
`make validate` as `make check-r2-rehearsal`. It copies the working tree to a scratch checkout
with its own git history and runs the commands of this file as an operator would: the input
check, the dry run, sessions in separate processes, the audit after each, the stage export, the
freeze lines and the commit, a retest under the gap, the extension with `PRIOR=`, and a
consensus pass on a stand-in manifest. Between them it provokes the failure modes above that a
program can provoke. A driver types one fixed sequence for every frame; no image is fetched or
shown; the placeholder records exist only in the scratch directory and are deleted with it;
the registered analysis is run on an empty second-rater store.

Its last part (D135) rehearses the order of the analysis. Two placeholder raters type answers
that are a function of a hash of the frame id, the second differing from the first on a planted
subset, so the frames that must go to adjudication are known before the analysis runs. The
analysis is run on those two stores, never on the first rater's real one: before the second
placeholder pass is complete (where C3 was found; the step now checks that the run names no
frame, writes no manifest and refuses one left on disk), after it, with the consensus pass partial, with adjudication
declared skipped, and with it complete. The consensus pass runs on the manifest the analysis
wrote. Only statuses, key names and counts of placeholders are kept; what the scratch analysis
computed from placeholders is deleted unread. `docs/R2-REHEARSAL.md` is the step-by-step
record, including the two open conflicts above. It is not a labelling pass and nothing in it
is a result.

The dry run with `--images` was run once on each registered manifest on the machine this branch
was written on; it is a network-dependent check and is not part of `make validate`. Run it
again where the rater will sit; what it reported elsewhere says nothing about that machine.

## The rater sheet is a decision

`docs/PREREG-V2.md` says the second rater "reads `docs/RUBRIC.md` and nothing else, then
labels". `docs/R2-RATER-SHEET.md` describes keys and prompts and says nothing about what to
answer; `tests/test_r2_preflight.py` holds it to that mechanically (no model name, no figure,
no result document's content). Whether handing it over is inside "nothing else" is the owner's
call, not this branch's. The two ways that do not need a ruling: the operator reads the sheet
aloud, or the operator sits with the rater for the mechanics of the first frame without looking
at the image or the answers. Whichever is used goes in the session notes and in the decision
entry that reports the result.
