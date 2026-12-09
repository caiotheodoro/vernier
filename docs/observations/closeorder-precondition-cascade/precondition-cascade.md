# Close-order rehearsal precondition cascade

<!-- Rendered by scripts/closeorder_rehearsal_precondition_cascade.py from precondition-cascade.json. Do not edit. -->

This packet is procedural admission machinery. It runs no validation and none of the three heavyweight rehearsals. It chooses no owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv or close question.

## Validation stop rule

The committed wave-27 verifier copy (`docs/observations/closeorder-precondition-cascade/w27-verifier.md`, SHA-256 `ac005b5a236b79f006f61f80d6bfeb5ded3ced05856655d9a29c381ae76137e8`) is about `54411056f3d97a80a4700c48d12c40d547fd1dc1`. Its classification is **completed red (rc=2). Not interrupted, not green.**

- **B1 — exact-head validation is completed red, locally (twice, independently) and hosted.** 11 tests fail in `make validate`; run `48188975746` is failure. No green exact-head validation exists.
- **B2 — close remains stopped on unrun rehearsals and an unledgered tail.** `make waiver-followup-rehearse`, `make waiver-runbook-rehearse` and `ci_held_owner_packet.py --rehearse-in-history` were not run; the six red runs on this branch are not in the red ledger or archive; wave 27 is not yet closed in `docs/archive/`; `paper-stamp` retake is due.

Under this lane's strict rule, a rehearsal may be admitted only from a canonical `validation-log-v2` whose `rc` is zero, whose worktree was clean, whose command is `make validate` or `make -k validate`, whose Python is 3.11, and whose head is exactly the integration checkout HEAD at admission time. Red, absent or non-exact evidence is a NO-GO. The verifier's bottom line also names the rehearsals as the next lawful steps; that sequencing tension is exposed in the JSON and is not decided here.

The red validation files mechanically extracted from the report are `tests/test_ci_held_owner_packet.py`, `tests/test_history_waiver_followup.py`, `tests/test_history_waiver_owner.py`. Whether that set is exactly the rehearsal-freshness gates is `true`; whether the strict red-stop rule deadlocks at the verified baseline is `true`. This packet does not resolve that deadlock.

## Encoded cascade after lawful admission

1. **admission** — `python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <canonical-green-exact-head-validation.log>`
   - the strict red-stop precondition of this lane, evaluated once before the cascade starts; a green log is admission evidence, not a rehearsal result, and the later rehearsal commits make a fresh final validation necessary rather than retroactively invalidating this admission
2. **pre-rehearsal-input-freshness** — `python3 scripts/waiver_rehearsal_chain.py status --json`
   - offline admission evidence that space-stats, removal-patch, cleanup-evidence, followup-clone and followup-github are current; if any is stale, retake exactly that prerequisite in waiver-chain order before the first rehearsal
3. **post-delete-rehearsal** — `make waiver-followup-rehearse`
   - commit exactly: `docs/HISTORY-WAIVER-FOLLOWUP.json`, `docs/HISTORY-WAIVER-FOLLOWUP.md`
4. **runbook-rehearsal** — `make waiver-runbook-rehearse`
   - commit exactly: `docs/HISTORY-WAIVER-OWNER-CHECK.json`, `docs/HISTORY-WAIVER-OWNER-CHECK.md`
5. **waiver-owner-package** — `make waiver-owner-d149-d211 && make check-waiver-owner-d149-d211`
   - commit exactly: `docs/WAIVER-OWNER-D149-D211.json`, `docs/WAIVER-OWNER-D149-D211.md`
6. **held-run-history-rehearsal** — `python3 scripts/ci_held_owner_packet.py --rehearse-in-history`
   - commit exactly: `docs/observations/held-run-owner-packet/history-rehearsal.json`, `docs/observations/held-run-owner-packet/packet.json`, `docs/CI-HELD-RUN-OWNER-PACKET.md`, `docs/OWNER-DECISION-DOSSIER.json`, `docs/OWNER-DECISION-DOSSIER.md`
   - only inside the exact two-commit procedure of docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md
   - the readiness package requires a bootstrap commit before this retake commit; the exact staged additions, modifications and deletion are in the JSON `two_commit_procedure` block

## Input freshness and retake triggers

- `make waiver-followup-rehearse` at close-chain position 5: input current: **false**.
  - `make validate` was not part of the run
  - removal rehearsal: it appended D340, and the next free entry in docs/DECISIONS.md is now D347; run `make waiver-followup-rehearse`
- `make waiver-runbook-rehearse` at close-chain position 6: input current: **true**.
- `python3 scripts/ci_held_owner_packet.py --rehearse-in-history` at close-chain position 8: input current: **false**.
  - program changed: `scripts/evidence_archive.py`
  - docs/observations/held-run-owner-packet/packet.json is not what the committed files give now: regenerate it with `python3 scripts/ci_held_owner_packet.py --write`
  - docs/CI-HELD-RUN-OWNER-PACKET.md is not what the committed files give now: regenerate it with `python3 scripts/ci_held_owner_packet.py --write`
  - docs/observations/held-run-owner-packet/history-rehearsal.json was taken on other reports, tolerance source or gate programs than the ones here (gate/tolerance program input(s): changed scripts/evidence_archive.py): retake it with `python3 scripts/ci_held_owner_packet.py --rehearse-in-history`

Direct pre-rehearsal inputs from the waiver chain:
- `space-stats` (`make space-stats`): current **true**.
- `removal-patch` (`python3 scripts/history_waiver_cleanup.py patch --write`): current **true**.
- `cleanup-evidence` (`make waiver-cleanup-observe`): current **true**.
- `followup-clone` (`make waiver-followup-clone`): current **true**.
- `followup-github` (`make waiver-followup-github`): current **true**.

Downstream close records already stale, but not blockers to starting the rehearsal cascade:
- `hf-plan` (`make hf-plan`)
  - `python3 scripts/hf_publish.py --check` exits 1: hf-publish check: FAIL
- `availability` (`make availability`)
  - `python3 scripts/check_release_metadata.py` exits 1: docs/AVAILABILITY.json compared `space/public/data/stats.json` (Hub space `data/stats.json`) as it was at 10ed6f42efca; the file has changed since: run `make availability` on the committed tree and commit the snapshot
- `paper-stamp` (`make paper-tables`)
  - `make check-paper-stamp` exits 1: Run `make paper-tables` on a clean tree and commit paper/generated/provenance.tex alone, in its own commit (never amend).

These stale inputs are retake triggers, not permission to edit evidence in place. The readiness packages are byte-fixed-point inputs to execution; their live check problems are in the JSON.

## Limits

This artifact is not a rehearsal, validation evidence, a green claim or a close record. It does not convert failure or interruption evidence into success. Frozen pre-registration, rubric, membership and label inputs are neither read nor written by the lane logic. No decision entry is added here because that append would itself move the post-delete rehearsal's next-free-entry freshness blocker. The exact ordering tension between the worker lane's red-stop rule and the verifier's stated next steps remains visible for integration/owner resolution.
