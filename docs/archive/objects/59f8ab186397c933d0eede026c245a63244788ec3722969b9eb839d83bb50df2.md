# vernier wave-21 integration report

**Status: integration pushed as an honest preservation checkpoint; close-order validation is still in progress.** This report is not a green validation claim, not a close claim, and not an owner, waiver, held-run, publication, deposit, tag, pull-request or arXiv decision. All of those remain **NOT DECIDED**.

## Integration identity

- Project: `vernier`
- Integration branch: `hillclimb/w21-integrated-vernier`
- Base branch: `hillclimb/w20-integrated-vernier`
- Base head: `8104946be5b91b0400ca157ff956a7d3e8ae935b`
- Current preservation/integration head: `57f460fb3a802855eb807810be62fdbbe6125ee1`
- The branch was pushed at `57f460fb3a802855eb807810be62fdbbe6125ee1` on explicit checkpoint-safety instruction. Earlier, `6469fa7840d6bdb78c087f94a07c99e7e6a60634` had been pushed as the first preservation checkpoint.

## Checkpoint disposition

Nine worker checkpoints were accepted and merged; one was rejected.

| Lane | Worker head | Decision after integration renumbering | Disposition |
|---|---:|---|---|
| `hillclimb/w21/vernier-registered-boundary-downstream-cascade-repair` | `28e475e29489` | D283 | accepted; downstream registered-boundary evidence retaken after the gate-admission accounting |
| `hillclimb/w21/vernier-wave20-redrun-ledger-archive-completion` | `7f17047df950` | D284 | accepted; wave-20 hosted red evidence recorded, archived and ledgered as failure |
| `hillclimb/w21/vernier-redledger-strict-tail-closechain-endgame` | `f100acaf718f` | D285 | accepted; strict ordered red-ledger tail composed |
| `hillclimb/w21/vernier-waiver-followup-runbook-rehearsal-closeorder` | `06b0fce7b17b` | D286 | accepted; interrupted rehearsal evidence preserved and close-order retake packaged |
| `hillclimb/w21/vernier-owner-dossier-postdelete-publication-currency` | `7d643eff7dfe` | D287 | accepted; dependency-aware owner/postdelete/publication cascade repair |
| `hillclimb/w21/vernier-integration-report-finalization-dates-wording` | `09517c1bbb8f` | D288 | accepted; report wording/date provenance constrained to exact evidence |
| `hillclimb/w21/vernier-snapshot-fixedpoint-postrepair-rehearsal` | `143739842c77` | D289 | accepted; post-repair snapshot cycle rehearsed in scratch, not falsely executed on the worker branch |
| `hillclimb/w21/vernier-adversarial-w20-verifier-integration-audit` | `de77833f94b8` | D290 | accepted; verifier findings composed as machine-visible procedural debt |
| `hillclimb/w21/vernier-negative-evidence-composition-completion` | `77f90ca375d3` | integrated first; no separate post-collision number needed | accepted; negative postdelete evidence composed into close-chain and snapshot claims |

Rejected:

| Lane | Worker head | Reason |
|---|---:|---|
| `hillclimb/w21/vernier-hosted-25failure-cluster-repair` | `6b783a0b5414` | rejected as a partial duplicate of narrower accepted lanes. It combined boundary cascade and red-run evidence continuation already covered more completely by specialized lanes; merging it would duplicate generated evidence without adding the missing heavyweight rehearsal/close-order execution. |

## Boundary and scientific-honesty constraints

The frozen paths named in the integration instructions were not edited: `docs/PRE-REGISTRATION.md`, `docs/PREREG-V2.md`, `docs/RUBRIC.md`, the frozen membership inputs and frozen label/tool inputs. The direct frozen diff was empty and `make check-frozen` passed earlier in the integration sequence. No gate was weakened, no number was invented, no red run was relabelled green, and no owner/held/waiver decision was taken.

Decision-entry collisions were resolved by consistent renumbering of unmerged post-hoc entries into D283-D290, with integration composition recorded as D291. The wave-20 archive objects were not rewritten for cosmetic renumbering.

## Integration-authored repair sequence through `57f460f`

The branch contains the nine accepted checkpoint merges plus these integration repair commits after the first preservation checkpoint:

1. `0a6ed7a` — repaired hosted-validation evidence wiring, including admission of the correctly accreted wave-20 validation-log artifact for run `47685294283` and regeneration of stale held-run/close-audit evidence.
2. `21d6d4d` — preserved the first completed wave-21 post-delete rehearsal exactly as a canonical negative record at that commit. That commit is retained in history and was not rewritten.
3. `46806f3` — copied that negative record byte-for-byte to `docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.{json,md}` and restored the canonical followup files to their prior pending-record bytes, because keeping the negative record canonical poisoned owner-dossier consistency while also destroying the distinction between preserved negative evidence and the current pending rehearsal record.
4. `ce0c860` — repaired the post-delete cascade so `docs/POSTDELETE-EXECUTION-READINESS.{json,md}` is an explicit cascaded artifact alongside the owner dossier; adapted the wave-20 audit to the correct post-delete owner-question shape; updated the exact tests rather than weakening them.
5. `140593a` — classified the preserved wave-21 negative rehearsal markdown as dated negative evidence for the snapshot-claim rule.
6. `57f460f` — refreshed the readiness package's dependency pins after that classification repair.

## Exact hosted red evidence already known

Run `47710021766` ran on preservation checkpoint `6469fa7840d6bdb78c087f94a07c99e7e6a60634` and finished `completed/failure`. Its validate artifact is a canonical `validation-log-v2` log: clean tree, head `6469fa7840d6bdb78c087f94a07c99e7e6a60634`, command `make validate`, exit `2`, with **12 failed, 3989 passed, 9 skipped**. The failed tests were exactly the expected stale snapshot/waiver-rehearsal currency classes plus the substantive integration defects subsequently repaired: the outdated validation-log artifact exact list, stale held-run/close-audit evidence, post-delete cascade/readiness non-fixed-point behavior, and wave-20 audit post-delete shape. The Space job also failed because the snapshots were stale. This run is red evidence only and is not represented as validation of the final integration.

Pushing `57f460f` created run `47716097675`, which completed **failure**. Its validation-log artifact (`validation-log-57f460fb3a802855eb807810be62fdbbe6125ee1`, zip sha256 `23258519e71f1f2734bbc2d759a9473933d5876a6d031878f487aea10cbf7898`) records **12 failed, 3983 passed, 9 skipped, 6 errors** in the validate step. The failing files are the still-unrehearsed waiver/snapshot currency classes (`test_history_waiver_cleanup.py`, `test_history_waiver_followup.py`, `test_history_waiver_owner.py`, `test_check_release_metadata.py`, `test_hf_publish.py`, `test_snapshot_freshness.py`); the previously repaired cascade/audit/validation-artifact classes are absent. This is red evidence only and is not represented as final validation.

## First post-delete rehearsal: completed negative evidence, preserved

The first full post-delete rehearsal of the integration was not interrupted. It completed and **did not hold** at head `6469fa7840d6bdb78c087f94a07c99e7e6a60634` with removal-input digest `93b818efcfa4ec1f50ae94037e3dba5ea4bce975743b5153276826004aebbf67`. Fourteen pre-validation mechanics steps were as expected; the final `make -k validate` step failed. In the post-removal tree it observed `12 failed, 3972 passed, 26 skipped`, with unexpected failures in close audit, held-run readiness, owner-publication cascade, validation-log artifact, and wave-20 audit tests, and with `docs/POSTDELETE-EXECUTION-READINESS.json` rewritten during validation. That negative record is preserved byte-for-byte under `docs/observations/waiver-rehearsal/` and is not used as success evidence.

## Repairs validated before the second rehearsal

Focused validation after the repairs, before launching the second full rehearsal:

- `tests/test_w20_integration_audit.py`, `tests/test_post_delete_cascade.py`, and `tests/test_owner_publication_cascade.py`: **27 passed**.
- Strict mypy over `scripts/post_delete_cascade.py`, `scripts/w20_integration_audit.py`, `tests/test_post_delete_cascade.py`, and `tests/test_owner_publication_cascade.py`: clean.
- `python3 scripts/post_delete_cascade.py --check`: every cascaded artifact current.
- `python3 scripts/owner_publication_cascade.py --check`: every artifact current in dependency order.
- `python3 scripts/w20_integration_audit.py --check`: current.
- `python3 scripts/close_verifier_adversarial_audit.py --check`: current, zero open procedural items, no owner decision or close claimed.
- `make check-postdelete-execution-readiness`: package current.
- Snapshot-claim classification tests passed apart from the expected still-stale pre-close availability snapshot failure in the broader release-metadata repository test.
- `make privacy-gate`: passed before each repair commit.

These are focused/static checks, not full final-head validation.

## Heavyweight close-order work currently in progress

A clean-tree waiver preflight at `57f460fb3a802855eb807810be62fdbbe6125ee1` returned GO (partial only because no baseline probe was requested): correct rule, Python 3.11, `PYTHONPATH=src`, external validation-log path, no competing rehearsal process, cheap gates passing, removal-patch record current, runbook prerequisite present, and Space statistics current.

The second full post-delete rehearsal was then launched with:

```bash
PATH=$PWD/.venv/bin:$PATH PYTHONPATH=src python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log /tmp/w21-waiver-preflight3.log
```

At final report write time it is still running inside the post-removal `make -k validate` pytest phase: parent PID 1386636, pytest PID 1419920, pytest CPU-active for more than forty minutes on a heavily loaded shared machine. Because it is incomplete, it is neither positive nor negative evidence yet; no interrupted-validation claim is made. The first negative rehearsal remains preserved separately and cannot count as success.

## Remaining obligations

If the second post-delete rehearsal completes and holds, the required order remains: commit the positive followup record; run and commit the runbook rehearsal; retake the waiver owner package and any dependency-cascade artifacts; verify pre-push close-order freshness; push the actual close-order head; retake snapshots only after content is correct and pushed; retake continuity and owner dossier; retake the run record after hosted runs finish; observe and ledger every red run strictly (including `47710021766`, `47716097675`, and any further red push); retake ledger-dependent close artifacts; run the privacy absence and paper stamp steps; push the candidate; and close only if the exact candidate's newest hosted run is completed with conclusion success. If it is red, it must be ledgered and repaired forward, never closed on.

## Current bottom line

Nine checkpoints are accepted and one is rejected. The integration branch is coherent and preserved on origin at `57f460fb3a802855eb807810be62fdbbe6125ee1`, but it is **not closed and has no final green hosted validation**. Both hosted preservation-head runs completed red and must be ledgered in the later strict red-ledger phase; they are not greenwashed here. The second post-delete rehearsal is still incomplete and CPU-active, so no close-order continuation was honestly possible in this integration session. Owner, waiver, held-run, publication, deposit, tag, pull-request and arXiv questions remain **NOT DECIDED**.
