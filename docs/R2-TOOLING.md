# The blind second-rater workflow: what the tooling checks, and what it cannot

`docs/PREREG-V2.md` is the specification of the second-rater study and is frozen. This file
describes the tooling around it and adds nothing to what is registered: no hypothesis, no
threshold, no change to which frames are labelled or in what order. It needs a
`docs/DECISIONS.md` entry when it is merged; none is written on the worker branch, because
entry numbers are assigned on the sprint branch.

No second-rater label exists at the time of writing. Nothing below is a result.

## The rule the tooling exists for

Human labels against `docs/RUBRIC.md` are the only ground truth (`AGENTS.md` rule 3). A judge's
output, or any model's, is never recorded as a human label, never shown to a rater, and never
used to fill a gap in a pass. The tooling enforces the parts of that which code can enforce and
says which parts it cannot.

## What a `--frame-manifest` run now does

`scripts/human_labels_cli.py --frame-manifest` is the only path a second rater uses. Before the
first frame of a run it stops, with exit status 2 and nothing written, if any of these holds:

| condition | why it stops |
|---|---|
| the rater id names a model (`gemini`, `qwen`, `judge`, ...) | a rater is a person; this applies in every mode, not only manifest runs |
| a manifest named `V2-R2-153` or `V2-EXTRA-117` does not have the SHA-256 `docs/PREREG-V2.md` records | the frames would not be the registered ones |
| the manifest's bytes differ from an earlier session of the same pass | the seeded order and the frame set would differ part-way through a pass |
| the audit log's hash chain does not verify | the trail has been edited; extending it would make it look continuous |
| the pass file is not byte-for-byte what the audit log last saw | labels were added, removed or changed outside the CLI |

The last one can be waived with `--accept-store-drift`, which continues and writes a
`store_drift_accepted` event holding both hashes. The waiver is on the record; it does not
remove the edit from view. None of the other four can be waived.

On start the CLI prints how many manifest frames are labelled and how many are pending, so a
resumed run says where it is resuming from. The label file is now replaced by rename
(`HumanLabelStore._replace`): the whole pass is rewritten on each label, and a crash during a
plain write would have truncated every label collected so far.

## The audit log

`data/labels/<rater>/audit.jsonl`, written by `vernier.labels.audit`. One JSON object per line,
each carrying `seq`, `prev` (the previous event's hash) and `hash`.

| event | written when | holds |
|---|---|---|
| `session_start` | a manifest run begins | manifest name and SHA-256, frames done and pending, pass-file SHA-256, rubric revision, SHA-256 of the CLI source, `--min-separation-days`, `--stop-after` |
| `frame_presented` | before the image is opened | frame id, pass, manifest, position in the rater's seeded order |
| `label_recorded` | after the label is written | the same, plus `labelled_at`, `seconds_spent`, pass-file SHA-256 after the write |
| `store_drift_accepted` | `--accept-store-drift` was needed | what differed, and the pass-file SHA-256 |
| `session_end` | the run ends | `complete`, `stop_after`, `interrupted`, `none_eligible` or `error:<type>`, and labels written this run |

No event holds an answer. `AuditLog.append` refuses a key that is an answer field of
`HumanLabel`, and the chain check reports one if it is found in a file.

`frame_presented` is logged before the viewer opens, so a frame shown and abandoned (Ctrl-C
mid-frame) is on the record as an exposure. On resume the same frame is offered again, and the
export lists it under `presented_more_than_once`. Its `seconds_spent` covers the last showing
only.

Runs without `--frame-manifest` write no audit log. The first rater's existing labels predate
it and are not back-filled.

## The auditor

    python3 scripts/r2_audit.py                       # frozen inputs and blinding
    make r2-audit RATER=<r2>                          # ...and that rater's store, warnings fatal
    python3 scripts/r2_audit.py --rater <r2> --strict --out data/labels/<r2>/audit_export.json

| check | passes when |
|---|---|
| `prereg_v2_hash` | `docs/PREREG-V2.md` matches its committed SHA-256 |
| `manifest_hashes` | both manifests match the hashes in the registration and in the CLI |
| `manifests_blind` | every record is a bare `FrameRef`, no label field, no duplicate |
| `manifests_from_frozen_pools` | every record equals its frozen `G200-*` record; the manifests are disjoint |
| `labelling_path_blind` | the CLI and `vernier.labels` import no judges module and hold no path to a judge artifact |
| `rater_is_a_person` | the rater id is a plain name and names no model |
| `store_records` | every record carries this rater and this pass, once, on a known frame, in time order, and satisfies rubric rule 12 |
| `retest_has_primary` (warn) | no retest label sits on a manifest frame the rater has not primary-labelled |
| `presentation_order` (warn) | a manifest's primary labels are a prefix of the seeded order, in order |
| `audit_chain` | the log's hash chain verifies and no event holds an answer |
| `labels_attested` (warn) | every label on a manifest frame has a `label_recorded` event |
| `log_matches_store` | times, durations and order agree, no logged label is missing, and each pass file has the hash the log last saw |
| `sessions_used_registered_manifests` | every session on a registered manifest name ran on the registered bytes |

Exit status is 1 on a `fail`, and with `--strict` on a `warn`. Use `--strict` for a second
rater. The export (`--out`) is deterministic and holds file hashes, counts, times, the session
list and the checks; it holds no answer, and the script raises rather than write one.

The auditor opens no judge output and no other rater's directory, and compares a label to
nothing. It computes no agreement figure and no judge-against-human figure, so running it
before adjudication does not breach the order `docs/PREREG-V2.md` fixes. A test runs it with
every read of a judge artifact turned into an error.

## Where it goes in the sequence

`docs/R2-RUNBOOK.md` is the operator's step-by-step for the whole study (input check, dry run,
sessions, one audit export per stage, failure modes). The short form:

After the second rater finishes and before `make inter-rater-v2`:

    make check-label-rules
    make r2-audit RATER=<r2>
    make inter-rater-v2 RATER=<r2>

`scripts/inter_rater_v2.py` does not require the audit to have passed. That
is a gap: the analysis will run on an unattested store. Wiring the audit in as a precondition
changes what the registered analysis script does and is left for a decision entry. The audit
tooling did not change the script; D144 later did, for one thing only: before both raters have
finished a manifest it no longer compares their answers on it, so a run in the middle of a pass
names no differing frame and writes no adjudication manifest
(`tests/test_inter_rater_v2_blinding.py`).

## What the first rater's store looks like under the audit

`python3 scripts/r2_audit.py --rater caio` is expected to report warnings, and reports them
rather than hiding them: the labels predate the audit log (`labels_attested`), they were
collected in the pre-manifest order (`presentation_order`), and some retest labels drawn from
`R100` sit on manifest frames with no primary label (`retest_has_primary`). The last means the
first rater has already seen those extension frames once, in a retest, before any primary pass
on `V2-EXTRA-117`. Run the command for the counts; none is written here.

## What this does not establish

- **That a human produced the labels.** The chain is not a signature. Someone who rewrites the
  label file and recomputes every hash in the log produces a store that passes. The trail makes
  an accidental or careless change visible: an edited file, an imported file, a reordered file,
  a swapped manifest.
- **That the rater was blind outside the tool.** The registration requires the second rater to
  have read `docs/RUBRIC.md` and nothing else. No program can check what a person read.
- **That the rater id check is complete.** It is a list of substrings. A model's labels filed
  under a person's name pass it; the attestation check is what catches a file that did not come
  through the CLI.
- **That the clock is right.** Every time in the log and the labels is the labelling machine's.
  The `--min-separation-days` gap rests on it.
- **Anything about the labels' content.** Passing the audit says the workflow was followed, not
  that the labels are correct.

## Tests

`tests/test_r2_audit.py`. The end-to-end test drives the real CLI over the real `V2-R2-153`
manifest with a stub typing fixed answers into a temporary store, interrupts it twice, resumes,
and audits the result. Those answers are test fixtures under a made-up rater id in a temporary
directory. They are not labels, and nothing is written under `data/labels/`.
