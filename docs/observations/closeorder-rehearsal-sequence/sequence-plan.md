# Close-order rehearsal sequence plan

<!-- Rendered by scripts/closeorder_rehearsal_sequence.py from sequence-plan.json. Do not edit. -->

A plan and a preflight. It runs no rehearsal and no validation, and decides none of: owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv, close.

No freshness reading, digest of a rehearsal record or validation result is stored here; `--preflight` reads them from the checkout, so the plan stays true across the retakes it describes and changes only when a program that owns part of the order changes.

Ask the checkout with `python3 scripts/closeorder_rehearsal_sequence.py --preflight --validation-log <canonical validation log of HEAD>`.

## Sequence

1. **admission** — `python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <canonical-green-exact-head-validation.log>`
   - controls: `green-exact-head-validation-log`, `clean-work-tree`, `python-3-11`, `retake-order-exists`
   - complete when: every control holds; asked again before each heavyweight step, because a commit moves HEAD away from the log
2. **pre-rehearsal-input-freshness** — `python3 scripts/waiver_rehearsal_chain.py status --json`
   - records: `space-stats`, `removal-patch`, `cleanup-evidence`, `followup-clone`, `followup-github`
   - controls: `every-prerequisite-could-be-asked`, `prerequisite-records-of-this-checkout`
   - complete when: every named record is of this checkout; a stale one is retaken by its own command in waiver-chain order and committed before the first rehearsal
3. **post-delete-rehearsal** (heavyweight) — `make waiver-followup-rehearse`
   - after: `admission`, `pre-rehearsal-input-freshness`
   - controls: `green-exact-head-validation-log`, `clean-work-tree`, `python-3-11`, `retake-order-exists`, `upstream-steps-complete`, `postdelete-execution-package-go`
   - complete when: `history_waiver_owner.post_delete_rehearsal_problems` is empty; a record whose run did not include `make validate` is not complete
   - commit exactly: `docs/HISTORY-WAIVER-FOLLOWUP.json`, `docs/HISTORY-WAIVER-FOLLOWUP.md`
4. **runbook-rehearsal** (heavyweight) — `make waiver-runbook-rehearse`
   - after: `post-delete-rehearsal`
   - controls: `clean-work-tree`, `python-3-11`, `retake-order-exists`, `upstream-steps-complete`
   - complete when: `history_waiver_owner.runbook_rehearsal_problems` is empty after the post-delete record is committed
   - commit exactly: `docs/HISTORY-WAIVER-OWNER-CHECK.json`, `docs/HISTORY-WAIVER-OWNER-CHECK.md`
5. **waiver-owner-package** — `make waiver-owner-d149-d211 && make check-waiver-owner-d149-d211`
   - after: `post-delete-rehearsal`, `runbook-rehearsal`
   - controls: `clean-work-tree`, `upstream-steps-complete`
   - complete when: `waiver_owner_decision_package.check` is empty
   - commit exactly: `docs/WAIVER-OWNER-D149-D211.json`, `docs/WAIVER-OWNER-D149-D211.md`
6. **held-run-history-rehearsal** (heavyweight) — `python3 scripts/ci_held_owner_packet.py --rehearse-in-history`
   - only inside the two-commit procedure of `docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md`
   - after: `post-delete-rehearsal`, `runbook-rehearsal`, `waiver-owner-package`
   - controls: `clean-work-tree`, `python-3-11`, `upstream-steps-complete`, `heldrun-execution-package-current`, `heldrun-two-commit-preflight-go`
   - complete when: `ci_held_owner_packet.rehearsal_input_drift` is not stale and `ci_held_owner_packet.check` reports no finding
   - commit exactly: `docs/observations/held-run-owner-packet/history-rehearsal.json`, `docs/observations/held-run-owner-packet/packet.json`, `docs/CI-HELD-RUN-OWNER-PACKET.md`, `docs/OWNER-DECISION-DOSSIER.json`, `docs/OWNER-DECISION-DOSSIER.md`
7. **generated-followers** — `python3 scripts/closeorder_rehearsal_precondition_cascade.py --write`
   - after: `held-run-history-rehearsal`
   - controls: `upstream-steps-complete`
   - complete when: the committed precondition cascade packet is what its generator writes now; every rehearsal commit above moves it, so it is asked last
   - commit exactly: `docs/observations/closeorder-precondition-cascade/precondition-cascade.json`, `docs/observations/closeorder-precondition-cascade/precondition-cascade.md`
8. **final-exact-head-validation** (heavyweight) — `make validate`
   - after: `generated-followers`
   - controls: `upstream-steps-complete`, `green-exact-head-validation-log-after-the-last-rehearsal-commit`
   - complete when: a canonical green log of the head that holds every commit above; this module reads such a log and never produces one

## Preflight controls

- `green-exact-head-validation-log`: a canonical validation log with rc=0, a clean worktree, `make validate` or `make -k validate`, Python 3.11 and head equal to HEAD (`closeorder_rehearsal_precondition_cascade.validation_log_blockers`)
- `clean-work-tree`: `git status --porcelain` is empty: every rehearsal clones the commit, not the work tree
- `python-3-11`: the interpreter asking is Python 3.11
- `retake-order-exists`: `history_waiver_owner.retake_order` is not circular and `close_chain.violations` of the encoded order is empty
- `every-prerequisite-could-be-asked`: no prerequisite's freshness question failed to start (`waiver_rehearsal_chain.CANNOT_ASK`); an unasked question is not a current record
- `prerequisite-records-of-this-checkout`: every prerequisite record is of this checkout (`waiver_rehearsal_chain.detect`)
- `postdelete-execution-package-go`: `postdelete_execution_readiness.preflight` ends in GO
- `upstream-steps-complete`: every step this one depends on is complete, in order; a record that reads current while an earlier step is owed is provisional
- `heldrun-two-commit-preflight-go`: `heldrun_rehearsal_execution_readiness.preflight` reports no finding
- `heldrun-execution-package-current`: `heldrun_rehearsal_execution_readiness.check` reports no finding
- `green-exact-head-validation-log-after-the-last-rehearsal-commit`: the same log rule as admission, asked of the head that holds the last rehearsal commit; the admission log is of an earlier head and does not answer it

## Agreement of the order models

Read from `scripts/close_chain.py`, `scripts/waiver_rehearsal_chain.py`, `scripts/heldrun_rehearsal_execution_readiness.py`, `scripts/closeorder_rehearsal_precondition_cascade.py`.
The sequence, the close chain, the waiver chain and the held-run package agree on the order.

## Held-run in-history rehearsal: byte dependencies and order dependencies

Fingerprinted programs: `scripts/ci_held_owner_packet.py`, `scripts/dinov2_owner_decision.py`, `scripts/check_ci_observations.py`, `scripts/dinov2_observations.py`, `scripts/evidence_archive.py`, `scripts/check_dinov2_reextraction.py`.

Fingerprinted report directories: `docs/observations/ci-runs-held`, `docs/observations/ci-runs`.

Fingerprinted programs that are waiver artifacts: none. Order dependencies: `post-delete-rehearsal`, `runbook-rehearsal`, `waiver-owner-package`.

The retake's fingerprint is its programs and the report files under the two directories; the upstream waiver steps are a sequencing dependency of the close order, enforced by the held-run package's preflight, not an input of the measurement.

Out of order (**worker-scope freshness retake; not a close-order rehearsal**): applies when the two-commit retake is run while `upstream-steps-complete` does not hold for `held-run-history-rehearsal`; it can make the packet's own freshness gates current and is a deviation to disclose in a decision entry; it does not complete `held-run-history-rehearsal` in this sequence, and `--preflight` keeps answering NO-GO for the step until the upstream steps are complete.

## Evidence classes

- **completed**: the command reached its end and its record is committed; green or red as recorded
- **interrupted**: incomplete: neither red nor green, never read as a completed positive or negative rehearsal, and retaken from the same step
- **provisional**: a later record that reads current while an earlier step is owed; asked again after the earlier step is committed

## Outside this sequence

- a test expectation that pins an earlier recorded observation is reset only in the open, with a decision entry, never by this sequence
- an owner ruling (a waiver, a held-run disposition) is the owner's dated entry; no step here stands for it
- if no green exact-head validation log can exist, admission stays NO-GO and the sequence does not start; this module does not resolve that
