# Validation-bearing post-delete rehearsal: log precondition

<!-- Rendered by scripts/postdelete_validation_log_precondition.py from packet.json. Do not edit. -->

This packet executes nothing. It runs no rehearsal and no validation, uses no network, and decides no owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv or close question.

## Two logs, not one

| | admission log | rehearsal log |
|---|---|---|
| taken on | the integration checkout | the scratch clone, on the commit the removal leaves |
| head | exactly the integration HEAD | the scratch commit; never the integration HEAD |
| rc | 0 | nonzero, as the record observed it |
| worktree | clean | clean |
| commands | `make validate`, `make -k validate` | `make -k validate` |
| python | Python 3.11.x | Python 3.11.x, as the record names it |
| read by | `python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <log>` | `python3 scripts/postdelete_validation_log_precondition.py --verify-log <log>` |

They are not interchangeable: a green exact-head log says nothing of the tree the removal leaves; a rehearsal log says nothing of the integration HEAD and is red by design.

## Required properties of the rehearsal log

- `envelope-canonical`: the bytes are a well-formed validation-log-v2: one header line, one trailer line, UTC times in order, absolute paths, a final newline. Made true by: scripts/validation_log.py validate_text.
- `command-exact`: command is exactly `make -k validate`; `make validate` without -k stops at the first failing gate and cannot show that no other gate failed. Made true by: scripts/history_waiver_followup.py rehearse_removal: provenance_header(['make', '-k', 'validate'], work).
- `worktree-clean`: worktree is `clean`: the scratch clone commits the removal before it validates. Made true by: scripts/history_waiver_followup.py rehearse_removal: the commit step precedes the header.
- `python-3-11-as-recorded`: python is `Python 3.11.x` and is the interpreter version the record names. Made true by: the record's `python` field and the header are written by the same process.
- `head-is-scratch-commit`: head is a full commit id that is neither the record's head_commit nor the integration HEAD: it is the commit made in the scratch clone, one the integration repository never holds. Made true by: scripts/history_waiver_followup.py rehearse_removal: `git commit` in the scratch clone before the header is read.
- `cwd-is-scratch-clone`: cwd ends in `vernier-waiver-removal-<random>/work`: the harness's own temporary clone, not the integration checkout. Made true by: scripts/history_waiver_followup.py rehearse_removal: tempfile.TemporaryDirectory(prefix='vernier-waiver-removal-').
- `started-after-rehearsal`: start is not before the record's observed_at, which is taken when the rehearsal begins. Made true by: the record's `observed_at` is written before any step runs.
- `rc-as-recorded`: rc equals the exit status the record's validate step observed. Made true by: wrap_captured_output(..., run.returncode, ...) and the step's `exit`.
- `rc-nonzero`: rc is not 0: D211 requires the two snapshot gates and the test suite to fail on the tree the removal leaves, so a zero exit cannot be this log. Made true by: scripts/history_waiver_followup.py removal_leaves_only_the_snapshots.
- `digest-as-recorded`: the SHA-256 of the log's bytes is the record's validate-step `log_sha256`. Made true by: scripts/history_waiver_followup.py rehearse_removal: `log_sha256: _sha256(log)` of the wrapped bytes.
- `failures-as-recorded`: the failing make targets and failing test files read again from the log's bytes equal the record's, and every pytest summary the record holds is in the log. Made true by: the same expressions the rehearsal applies to the same bytes.

Required of the record that names the log:

- `record-validation-bearing`: validate_ran and validate_requested are true, generated_by is `scripts/history_waiver_followup.py rehearse-removal --validate`, and the record neither carries another record's validation rows nor is a narrowed probe.
- `record-steps-complete`: the baseline, scratch-commit and validate steps are each present exactly once and the scratch commit left a clean tree.
- `record-rule-consistent`: the record's own D211 reading and carried-validation provenance raise no problem (`rule_problems`, `carried_validation_problems`).

The verdict, read only after every property above holds — `d211-holds`: the failures read from the log are exactly D211's: the two snapshot gates and `test`, the three required snapshot test files, a conditional one if and only if it failed before the removal, and no tracked file written; and every recorded step is ok.

- `refused`: a required property is missing: the bytes are not evidence about this record, in either direction.
- `validation-bearing-does-not-hold`: every property holds and the failures are not D211's: a completed rehearsal that does not hold; preserve it as failed evidence.
- `validation-bearing-and-holds`: every property holds and the failures are exactly D211's: the only reading under which the record may be committed as the validation-bearing rehearsal.

Not machine-checkable, and not claimed:

- that the log's head is a child of the record's head_commit carrying exactly the removal edit: the scratch clone is deleted when the rehearsal ends, so no later reader holds that commit.
- that python_executable is the environment the heavyweight environment contract probed: the field is machine-local provenance.

## Current gap

`docs/HISTORY-WAIVER-FOLLOWUP.json` (SHA-256 `d284e2b0758d15c25f9d1ec48c40423297983ea2a2d3c2599ce0267aa2452947`) was observed at 2026-12-09T07:42:57Z on commit `25f8e6519f7cc8f7f26306629bb53dc2812d1ce3` by `scripts/history_waiver_followup.py rehearse-removal`: validate_requested `false`, validate_ran `false`, all_ok `true`.

Its validation rows are carried from the rehearsal of `c498f335552b943fe97b364b6dc02b2142a90cbd` observed at 2026-12-06T08:59:03Z (exit 2; failing targets `check-hf-publish`, `check-release-metadata`, `test`; log SHA-256 `684da2e15e7d2925c8c8cbc60381764d77ac220b71fd600123981596180de1f2`). The record itself says they are not validation of `25f8e6519f7cc8f7f26306629bb53dc2812d1ce3`.

Kept files under `docs/observations/waiver-rehearsal/*.validate.log` with that digest: none.

A validation-bearing record is committed: **false**.

- `record-validation-bearing`: `make validate` was not part of the run (validate_ran is not true)
- `record-validation-bearing`: validate_requested is not true
- `record-validation-bearing`: generated_by is not `scripts/history_waiver_followup.py rehearse-removal --validate`
- `record-validation-bearing`: the validation rows are carried from another record; they are not validation of this record's head_commit
- `log-bytes-not-kept`: the validation log this record's rows were read from is in the tree only as its SHA-256; no kept file has that digest, so its properties cannot be read again

## The same rules on the kept logs

Every kept validation log of an earlier completed post-delete rehearsal, read by the same rules against the record kept beside it.

| log | bytes | record head | log head | rc | classification | findings |
|---|---:|---|---|---:|---|---|
| `postdelete-failed-172c7976e291-20261207T080746Z.validate.log` | 47626 | `172c7976e291` | `7231535a1c54` | 2 | `validation-bearing-does-not-hold` | none |
| `postdelete-failed-408fc4f6f831-20261208T201923Z.validate.log` | 89318 | `408fc4f6f831` | `335be59ba544` | 2 | `validation-bearing-does-not-hold` | none |
| `postdelete-failed-6af3dc85abfb-20261207T023654Z.validate.log` | 45602 | `6af3dc85abfb` | `ec358d5aa9c8` | 2 | `validation-bearing-does-not-hold` | none |
| `postdelete-failed-b4f11d827b61-20261208T144302Z.validate.log` | 75443 | `b4f11d827b61` | `287d14b8ec80` | 2 | `validation-bearing-does-not-hold` | none |

Counts by classification: `refused` 0, `validation-bearing-does-not-hold` 4, `validation-bearing-and-holds` 0.

## Lawful next step

1. **admission** — `python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <log>`
   - requires: a validation-log-v2 of the integration checkout: rc=0, worktree=clean, command one of `make validate`, `make -k validate`, Python 3.11, head equal to HEAD
   - a different file from the rehearsal log; it is never accepted in its place, nor the rehearsal log in its
2. **preflight-and-probe** — `blocks 1 to 4 of docs/POSTDELETE-EXECUTION-READINESS.md`
   - requires: a clean tree, Python 3.11, the lock, the cheap gates, a GO preflight and the narrowed probe
   - the probe is a control, never evidence of the full validation shape
3. **the-one-rehearsal** — `python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log "$LOGDIR/postdelete-validate.log"`
   - requires: block 5 of the same package, unchanged: no timeout, one process, the log kept outside the work tree
   - the `make waiver-followup-rehearse` recipe with the argument that keeps the log; without --keep-log only the digest survives
4. **read-the-kept-log** — `python3 scripts/postdelete_validation_log_precondition.py --verify-log "$LOGDIR/postdelete-validate.log"`
   - requires: exit 0, classification `validation-bearing-and-holds`, before anything is staged
   - exit 1 is a completed rehearsal that does not hold (failure branch, block 7); exit 2 is a refusal: the log and record do not belong together, so neither branch is taken until that is understood
5. **success-branch** — `block 6 of docs/POSTDELETE-EXECUTION-READINESS.md`
   - requires: the previous step exited 0 and the wrapper exited 0
   - then `python3 scripts/postdelete_validation_log_precondition.py --write` in its own commit: this packet is held to the record's bytes and is stale once the record is retaken

## Limits

- this packet is not a rehearsal, not validation evidence and not an admission.
- it does not say whether an admission log exists; that is asked live of the admission gate with the log in hand.
- it does not say whether the record is of this checkout's removal edit and decision entries; `--status` asks `make waiver-rehearsal-order`'s own function live.
- a preserved log that reads `validation-bearing-does-not-hold` stays failed evidence of the commit it names.
