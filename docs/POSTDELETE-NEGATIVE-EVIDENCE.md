# Post-delete negative evidence: the completed wave-19 rehearsal that did not hold

<!-- Rendered by scripts/postdelete_negative_evidence.py from docs/POSTDELETE-NEGATIVE-EVIDENCE.json. Do not edit: tests/test_postdelete_negative_evidence.py fails if this file is not that rendering. -->

**This page carries a negative result forward. It does not retake the rehearsal, weaken the rehearsal rule, or claim that the final wave-19 head was rehearsed.**

## What exactly is preserved

| file | sha256 | bytes | origin |
|---|---|---:|---|
| `docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json` | `4ff4f812890bf6d2c7184114240ea78b7f9341be3a3acd0efe03530995bad04d` | 9998 | the integrator checkout's exact uncommitted docs/HISTORY-WAIVER-FOLLOWUP.json after the failed rehearsal |
| `docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.md` | `5daa6b6899bf915ff78c72f51c6957fc848bcf43957f7747a7fc2a44920f8974` | 11332 | the integrator checkout's exact uncommitted rendered followup page after the failed rehearsal |
| `docs/observations/waiver-rehearsal/w19-postdelete-wrapper.log` | `46eadbabdb8baa0c65dd0637ad2ad46cc330b727a1a902e77babf44d9c6872b5` | 135 | the exact outer wrapper output preserved as /tmp/w19-waiver-rehearse.log |

## Scope

The rehearsal ran at `2026-12-06T13:59:13Z` on committed head `9ab0a654f9ec62493af2a41f70f9ff9ef8c6ccf0` with Python `3.11.18`. `validate_ran` is `true` and `all_ok` is `false`; the wrapper says `DOES NOT HOLD`: `true`.

a rehearsal of 9ab0a654f9ec62493af2a41f70f9ff9ef8c6ccf0, which is an ancestor of but not the final wave-19 integrated head 7f300c3aa5ced6d8d917c6a1b2703bdc34909585; it is not a measurement of that final head.

Commits between the rehearsed commit and the wave-19 integrated head: `f42603616360`, `d33f0fccfd88`, `7f300c3aa5ce`.

## What held and what failed

Steps before the full validation step: 14 of 14 as expected. Failed steps: `make -k validate on the committed tree the removal leaves`. the removal mechanics, cascade, commit and expected snapshot-freshness probe were as expected; the red step is the full validation step.

The validation step exited `2`; its pytest summary was `17 failed, 3854 passed, 25 skipped`. No tracked file was written: `true`.

| comparison | expected | observed | unexpected | missing |
|---|---|---|---|---|
| make targets | `check-hf-publish`, `check-release-metadata`, `test` | `check-hf-publish`, `check-release-metadata`, `test`, `typecheck` | `typecheck` | none |
| test files | `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_ci_held_owner_packet.py`, `tests/test_hf_publish.py`, `tests/test_integration_report_wording.py`, `tests/test_postdelete_execution_readiness.py`, `tests/test_snapshot_freshness.py`, `tests/test_validation_log_hosted_artifact.py`, `tests/test_w17_red_run_ledgering_rehearsal.py` | `tests/test_ci_held_owner_packet.py`, `tests/test_integration_report_wording.py`, `tests/test_postdelete_execution_readiness.py`, `tests/test_validation_log_hosted_artifact.py`, `tests/test_w17_red_run_ledgering_rehearsal.py` | none |

`tests/test_hf_dry_run.py`: failed before removal `false`, failed after removal `false`. passed both sides of the removal in this run, exactly as D211's conditional rule requires when the baseline is clean.

## Classification

The first table is direct evidence from the record; the cause column is analysis bounded by the wave-19 verifier report and later commit evidence, not a claim made by the rehearsal harness itself.

| item | classification | at the final wave-19 head | basis |
|---|---|---|---|
| `check-hf-publish` | expected post-delete snapshot casualty | expected before the close snapshots are retaken | D211: the removal appends a decision entry, moving the Space statistics hashed by the publish plan |
| `check-release-metadata` | expected post-delete snapshot casualty | expected before the close snapshots are retaken | D211: the removal appends a decision entry, moving the Space statistics hashed by release metadata |
| `test` | expected target, but with unexpected test-file failures inside it | the target is expected whenever the snapshot casualties exist; its extra files are classified below | the D211 rule expects `test` because the snapshot files fail; equality of the target list fails only when another target also fails |
| `typecheck` | unexpected strict-typecheck composition defect | still open | verifier finding B1: strict mypy failed on the new close-integration-checklist test annotations |
| `tests/test_check_release_metadata.py` | expected post-delete snapshot casualty | expected before the close snapshots are retaken | D211 required snapshot test file |
| `tests/test_ci_held_owner_packet.py` | unexpected held-run evidence/archive composition defect | still open | verifier finding B2: the held-run history rehearsal was stale and twelve wave-18 cited files were neither held nor declared not held |
| `tests/test_hf_publish.py` | expected post-delete snapshot casualty | expected before the close snapshots are retaken | D211 required snapshot test file |
| `tests/test_integration_report_wording.py` | unexpected stale time-bound wording expectation after the red ledger moved | superseded before the final wave-19 head; not evidence about that head without a retake | commits f426036 and d33f0fc repaired the self-test and examples after the rehearsed commit; the verifier's focused final-head batch passed |
| `tests/test_postdelete_execution_readiness.py` | unexpected generated procedural-artifact currency defect | still open | verifier finding B2: the execution-readiness package pinned older hashes of close-chain and waiver scripts |
| `tests/test_snapshot_freshness.py` | expected post-delete snapshot casualty | expected before the close snapshots are retaken | D211 required snapshot test file |
| `tests/test_validation_log_hosted_artifact.py` | unexpected accreted hosted-artifact census expectation | superseded before the final wave-19 head; not evidence about that head without a retake | commit d33f0fc repaired the census after the rehearsed commit; the verifier's focused final-head batch passed |
| `tests/test_w17_red_run_ledgering_rehearsal.py` | unexpected unreconciled close-order key composition defect | still open | verifier finding B2: the wave-17 rehearsal indexed the old adversarial-audit phase key after the post-ledger retake was renamed |

## Limits

- the detailed validation log bytes were not harvested with the record; only its SHA-256 is in the record, so no line-level log verification is possible from the committed evidence
- the pytest summary in the record names no errors, but the preserved evidence cannot independently rule out ERROR lines because the full log is absent
- the originating integrator worktree was dirty; the rehearsal harness says the scratch tree is the committed HEAD, so this is a provenance limitation rather than evidence that dirty files entered the scratch tree
- two unexpected test files had targeted repairs in commits after the rehearsed commit, so this record overstates the final wave-19 head if read without its scope
- the record is negative evidence about the wave-19 composition at the rehearsed commit, not proof that the removal mechanics failed and not a final-head post-delete verdict
