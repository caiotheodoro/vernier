# Wave-21 vernier integration report (machine-final evidence report; not a close)

Integration branch: `hillclimb/w21-integrated-vernier`
Base: `hillclimb/w20-integrated-vernier` at `8104946be5b91b0400ca157ff956a7d3e8ae935b`
Final preservation head: `57f460fb3a802855eb807810be62fdbbe6125ee1`

This report is machine-final only in the narrow sense that transitional hosted-run and rehearsal sentences in the preserved draft are superseded by exact completed-run records and the authoritative verifier input. It is not a validation-success verdict, a close report, a red-ledger completion report, an owner decision, a publication decision, or evidence that the operational close-order cascade has completed.

## Exact hosted-run evidence

At the hosted-run API observation recorded at 2026-12-07T00:55:05Z (read-only GitHub Actions run API GET), run 47716097675 attempt 1 on head `57f460fb3a802855eb807810be62fdbbe6125ee1` was status `completed` with conclusion `failure`. Its creation time was 2026-12-06T23:25:11Z; the creation time is not the observation time. The executable green gate admits only status `completed` with conclusion `success`; any other conclusion is not green, and even that exact pair is not by itself a close or owner decision.

At the hosted-run API observation recorded at 2026-12-07T00:55:05Z (read-only GitHub Actions run API GET), run 47710021766 attempt 1 on head `6469fa7840d6bdb78c087f94a07c99e7e6a60634` was status `completed` with conclusion `failure`. Its creation time was 2026-12-06T22:25:38Z; the creation time is not the observation time. The executable green gate admits only status `completed` with conclusion `success`; any other conclusion is not green, and even that exact pair is not by itself a close or owner decision.

Neither completed run is green. This finalization deliberately does not infer job-log test counts from the run objects; the verifier input below is the evidence for the failure taxonomy.

## Corrections to the draft's failure taxonomy and rehearsal state

1. The draft described the final failing files as confined to still-unrehearsed waiver/snapshot currency classes. The authoritative verifier evidence quoted below corrects that taxonomy: the cleanup fixture, part of the followup path, and the owner-test setup errors include a deterministic dependency-contract/fixture composition defect. That defect cannot be repaired merely by rerunning the close-order rehearsal or retaking dated snapshots.
2. The draft's first-run paragraph conflated hosted-run failure classes with classes observed in the separate post-removal rehearsal. The hosted-run artifact and the rehearsal record are distinct evidence objects and must not be merged causally.
3. The second full post-delete rehearsal is no longer an in-progress operation. It left no completion evidence, no keep-log, and no live process; it is interruption evidence only, neither positive nor negative completion.

## Authoritative verifier evidence for the cascade/fixture defect

> ## 7. Blocking finding B2 — part of the final red set is a substantive cascade/fixture composition defect, not merely rehearsal currency
>
> The integration report says the final failing files are confined to “still-unrehearsed waiver/snapshot currency classes” (`vernier-integration.md:57`). That is not accurate at test-cause granularity.
>
> The new cascade correctly makes post-delete execution readiness a cascaded artifact. The readiness input contract says both `scripts/postdelete_execution_readiness.py` and `scripts/waiver_rule_decision.py` are dependency entry points (`scripts/postdelete_readiness_inputs.py:30-33`) and raises `FileNotFoundError` when an entry point is absent (`scripts/postdelete_readiness_inputs.py:80-82`). The waiver fixtures copy scripts by following Python imports (`tests/test_history_waiver_cleanup.py:78-99`), but `waiver_rule_decision.py` is an operator entry point, not an import of the cascade. The owner-cascade fixture copies only `owner_decision_dossier.py`, `post_delete_cascade.py` and `validation_log.py` (`tests/test_history_waiver_followup.py:146-158`); the owner fixture then depends on a rehearsal built in that incomplete scratch repository (`tests/test_history_waiver_owner.py:112-129`).
>
> I reproduced the failure locally at the exact final head:
>
> ```text
> tests/test_history_waiver_cleanup.py::test_apply_removal_refuses_before_the_deletion_and_edits_after_it FAILED
> tests/test_history_waiver_followup.py::test_the_post_delete_path_runs_end_to_end_on_a_scratch_remote_and_leaves_the_repository_alone FAILED
> 2 failed in 6.62s
> ```
>
> The first is exactly `FileNotFoundError: dependency entry point is missing: scripts/waiver_rule_decision.py`. The hosted final log shows the same root cause in the followup test's post-delete cascade step, and the six `test_history_waiver_owner.py` setup errors occur because the fixture's rehearsal is not `all_ok`.
>
> This is not repaired merely by running the real post-delete rehearsal or retaking the dated snapshots. Either the scratch fixture must copy the complete dependency contract (at least the non-imported `waiver_rule_decision.py` entry point), or the cascade/readiness contract must deliberately change with tests and a decision record. As integrated, the branch cannot become green solely through the close-order rehearsal the report describes.

## Preserved checkpoint disposition

The checkpoint disposition below is carried from the pinned draft input as composition history. It is not reclassified as close evidence.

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

## Non-claims

No red run is greenwashed. No full post-delete rehearsal completion is claimed. No runbook rehearsal, owner package retake, publication snapshot, owner dossier final currency, privacy absence, paper stamp, strict red-ledger continuation, close record, owner decision, waiver decision, held-run disposition, tag, deposit, upload, pull request or arXiv action is claimed here.

## Source and mutation boundary

The immutable draft input is `docs/observations/integration-report-finalization/w21-draft-source.md` with sha256 `59f8ab186397c933d0eede026c245a63244788ec3722969b9eb839d83bb50df2`. The authoritative verifier input is `docs/observations/integration-report-finalization/w21-verifier-input.md` with sha256 `0dcd6c50b487d2ca52f7460af1dee370f2947f8486cee3dad8896ed491ad3e8f`. The outside reports are not edited. A change to either input, an exact hosted-run record, or this renderer makes `--check-final` fail until the finalization is regenerated and reviewed in a new commit.
