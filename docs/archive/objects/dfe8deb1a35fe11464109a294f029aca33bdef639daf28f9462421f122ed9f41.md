# vernier wave-22 integration report

**Status: integration pushed as a procedural repair composition; its exact head has completed hosted validation and is red, and the integration is not closed.** This report is not a green-validation claim, not a close claim, and not an owner, waiver, held-run, publication, deposit, tag, pull-request or arXiv decision. Those remain **NOT DECIDED**.

## Integration identity

- Project: `vernier`
- Integration branch: `hillclimb/w22-integrated-vernier`
- Base branch: `hillclimb/w21-integrated-vernier`
- Base head: `57f460fb3a802855eb807810be62fdbbe6125ee1`
- Final integration head: `186e405d145f3f3b142ad2335094414f607b0d23`
- Remote head verified after push: `186e405d145f3f3b142ad2335094414f607b0d23`
- Range shape against the wave-21 head: 7 checkpoint merge commits, 1 integration reconciliation commit, 71 files changed, 8,199 insertions and 210 deletions.
- Integration composition decision: D300 at `docs/DECISIONS.md:8290`.

No pull request was opened. The remote printed the usual GitHub pull-request hint after the branch push; no action was taken on it.

## Verifier residual disposition

The wave-21 verifier report at `/home/ubuntu/repos/hillclimb-notes/w21-reports/vernier-verifier.md` was treated as authoritative.

| Finding | Wave-22 disposition |
|---|---|
| B1 — exact wave-21 head `57f460fb3a802855eb807810be62fdbbe6125ee1` is hosted-red | Preserved as immutable red evidence. Runs `47710021766` and `47716097675` are now recorded, archived and ledgered as failures by the accepted strict-ledger lane. Neither is represented as green. The new wave-22 head is a different candidate and has its own hosted-validation obligation. |
| B2 — waiver scratch fixture/cascade dependency defect | Repaired by the accepted fixture/cascade lanes. `tests/test_history_waiver_cleanup.py:101-120` copies declared readiness entry points and non-script authority inputs rather than only the Python import closure. The verifier-named cleanup/followup regression tests and the owner-fixture preflight test pass at the integrated head. |
| B3 — close-order execution incomplete | Advanced lawfully but not completed. The interrupted second wave-21 rehearsal is harvested and classified as interruption evidence; wave-21 red runs are ledgered; a full post-delete rehearsal retake ran to completion and is negative evidence. Because it does not hold, later runbook/snapshot/close phases were not executed. |
| N1 — wave-21 negative evidence not mechanically composed | Addressed procedurally by the accepted negative-evidence lane: the first wave-21 negative record is pinned beside wave-19 evidence and carried into owner/close-chain procedural inputs without becoming success evidence. |
| N2 — shared bare mirror incomplete | Still transparent debt. The mirror was not mutated and is not treated as a complete replica. |
| N3 — byte-preserved archives make generic whitespace checks noisy | Preserved deliberately. No byte-preserved evidence was whitespace-normalized. |
| N4 — deterministic/reproduction evidence is scoped | The offline deterministic gate passes at the integrated head, but the printed scope limitation remains: h2 raw-corpus replays and DINOv2 re-extraction were not run. |
| N5 — verifier clone object provenance shared | Still open provenance debt; exact hashes, not mirror completeness, are the identity boundary. |
| Report correction R1 — final-failure taxonomy and first-run/rehearsal attribution | Corrected here: the wave-21 final hosted-red set included the substantive fixture/cascade defect, not merely snapshot currency; hosted-run failure classes and post-removal rehearsal failure classes are kept separate below. |

## Checkpoint dispositions

Seven checkpoints were accepted and are ancestors of `186e405d145f3f3b142ad2335094414f607b0d23`; three lanes were rejected.

### Accepted

| Lane | Worker head | Integrated decision | Assessment |
|---|---:|---|---|
| `hillclimb/w22/vernier-waiver-fixture-dependency-contract-repair` | `8e35577d18e8f330dc55d5c54c0f084a65872778` | D292 | Accepted. Real repair of the B2 fixture contract: scratch fixtures receive the full readiness authority-input surface, not only import-reachable scripts. |
| `hillclimb/w22/vernier-second-postdelete-rehearsal-harvest-classification` | `54d7b06b7cb6dc66aac2a18148af0da518ed2bbf` | D293 | Accepted. Byte-preserving harvest and classification of the second wave-21 rehearsal as `interrupted_before_completion`, with no positive/negative completion claim. |
| `hillclimb/w22/vernier-wave21-redrun-strictledger-completion` | `017241a681e1b72c63170f231b066b582c351af8` | D294 | Accepted. Wave-21 hosted red runs are observed, archived and ledgered as red; strict-ledger evidence is procedural and does not greenwash them. |
| `hillclimb/w22/vernier-wave21-negative-evidence-composition-pinning` | `93269ef0ff9eb66f3e113dc36a9395cc90d87767` | D295 | Accepted. The completed first wave-21 negative rehearsal is composed and byte-pinned beside wave-19 negative evidence without being read as success. |
| `hillclimb/w22/vernier-ownerdossier-postdelete-publication-cascade-endgame` | `6761e2f2b70dc63bc9a7bf7b38bbdaacaa268bf1` | D296 | Accepted. Dependency-aware owner/postdelete/publication cascade repair and machine-final wave-21 evidence reporting; no close or owner decision. |
| `hillclimb/w22/vernier-heavy-postdelete-rehearsal-retake-execution` | `f60e7e96e4fe7052e79a12f27a2c8e20dfc59eff` | D297-D298 | Accepted as negative execution evidence. The full post-delete rehearsal reached completion at worker-lane head `6af3dc85abfbafb5399564a43f117cf9eebb8489` and does not hold. This is valuable negative evidence, not a green checkpoint. |
| `hillclimb/w22/vernier-adversarial-w21-verifier-integration-audit` | `a539e7ed4f0d74e2e3065385ae1dc79e6fc2f8ed` | D299 | Accepted. Adds the hostile machine audit, corrects close-order fixed-point feasibility for ledger-dependent audit outputs, and independently preserves interruption evidence. Required integration reconciliation because it overlapped the specialized harvest lane. |

### Rejected

| Lane | Worker head | Reason |
|---|---:|---|
| `hillclimb/w22/vernier-hosted-redfailure-cluster-substantive-repair` | `221f51050d6808d2c1a0bcdd1f4b5986ad70505f` | Rejected as a narrower duplicate. Its only commit changes `tests/test_history_waiver_cleanup.py` by 22 lines, the same fixture-repair class already carried more completely by accepted lanes. It is not an ancestor of the integration. |
| `hillclimb/w22/vernier-runbook-waiverowner-closeorder-continuation` | `3f31fd70f117374cf04ecd8e07ec74ce4dde4e6f` | Rejected as a narrower duplicate of the accepted fixture repair and close-order packaging. Its pre-rehearsal record retakes are superseded by the integrated heavy rehearsal lane; it adds no distinct lawful heavyweight evidence. It is not an ancestor of the integration. |
| `hillclimb/w22/vernier-snapshot-fixedpoint-real-closeorder-execution` | `57f460fb3a802855eb807810be62fdbbe6125ee1` | Rejected because it made no worker commit beyond the wave-21 head and correctly refused its own close-order precondition. There was no candidate content to merge. |

Decision-number collisions across parallel workers were normalized in integrated order as D292-D299; D300 records the wave-22 composition. No frozen or registered text was edited to do so.

## Integration-authored reconciliation

Commit `186e405d145f3f3b142ad2335094414f607b0d23` (`integration: reconcile wave-22 interruption evidence composition`) does five things:

1. Keeps both independent wave-21 interruption evidence compositions rather than silently overwriting either: the specialized copy-preserving harvest under `w21-second-interrupted-*`, and the adversarial lane's independent harvest/classification under `w21-interrupted-run.json` plus `w21-second-rehearsal-interruption-harvest.json`.
2. Binds the adversarial classification into the readiness authority contract at `scripts/postdelete_readiness_inputs.py:24-47` and requires it in the input surface at `scripts/postdelete_readiness_inputs.py:51-66`.
3. Imports and checks that evidence in the readiness package at `scripts/postdelete_execution_readiness.py:36-38`, renders it at `scripts/postdelete_execution_readiness.py:230-246` and `:461-463`, adds its cheap-gate command at `scripts/postdelete_execution_readiness.py:67-70`, and checks it at `scripts/postdelete_execution_readiness.py:747-753`.
4. Retakes the generated evidence-archive status block in `docs/HANDOFF.md:306` so the archive checker states the true wave-22 position: wave 21 is closed as observation evidence, while this merged tree predates its own integration/verifier reports.
5. Adds typing annotations in `scripts/w21_integration_audit.py` needed for strict mypy; these do not change the generated audit surface.

The readiness writer reached a no-byte-moved second rewrite over 30 dependency-closed inputs. This was additive wiring, not a narrowing of the cascade contract and not a weakening of any gate.

## Frozen, privacy, secret and scientific-honesty posture

- The explicit frozen diff from wave-20 base `8104946be5b91b0400ca157ff956a7d3e8ae935b` to the integration head is empty for `docs/PRE-REGISTRATION.md`, `docs/PREREG-V2.md`, `docs/PREREG-V2.md.sha256`, `docs/RUBRIC.md`, `data/membership`, `data/labels` and `release/FROZEN-INPUTS.sha256`.
- `make check-frozen` passed: 25 frozen files match `docs/FROZEN.sha256`, and 21 frozen inputs match `release/FROZEN-INPUTS.sha256`.
- `make privacy-gate` passed with the standing limitation that `docs/private/` is absent, so the content-leak comparison had nothing to compare.
- `make secret-scan` passed: 991 tracked text files scanned, no credential-shaped string found.
- `git diff --check` was clean for the integration reconciliation commit.
- No scientific result artifact, label, membership input, registered record, registered section or lock file was edited.
- No commit in the integration range carries AI attribution trailers.

## Validation performed at the integrated head

These are the checks actually run locally at `186e405d145f3f3b142ad2335094414f607b0d23` using the reused Python 3.11.18 environment unless named otherwise.

### Focused pytest evidence

- `tests/test_w21_integration_audit.py`, `tests/test_w21_interruption_evidence.py`, `tests/test_postdelete_execution_readiness.py`, `tests/test_postdelete_negative_evidence.py`, `tests/test_owner_publication_cascade.py`, `tests/test_validation_log_hosted_artifact.py`: **80 passed in 58.93 seconds**.
- Verifier-named fixture/owner regressions plus Space statistics controls: **5 passed in 47.25 seconds**:
  - `tests/test_history_waiver_cleanup.py::test_apply_removal_refuses_before_the_deletion_and_edits_after_it`
  - `tests/test_history_waiver_followup.py::test_the_post_delete_path_runs_end_to_end_on_a_scratch_remote_and_leaves_the_repository_alone`
  - `tests/test_history_waiver_owner.py::test_preflight_says_go_when_everything_holds_and_no_go_for_each_reason`
  - `tests/test_export_space_data.py::test_n_decisions_equals_the_decision_log`
  - `tests/test_export_space_data.py::test_stats_only_rewrites_stats_and_never_frames`

The first broad focused batch initially exposed one real merge-composition failure: the adversarial interruption artifact was present but not bound into the merged readiness record. That failure was repaired by the integration reconciliation above; the batch then passed. No assertion was weakened.

### Typing and generated-artifact fixed points

- Strict mypy over `scripts/postdelete_execution_readiness.py`, `scripts/postdelete_readiness_inputs.py`, `scripts/w21_integration_audit.py`, `scripts/w21_interruption_evidence.py`, `tests/test_w21_integration_audit.py` and `tests/test_w21_interruption_evidence.py`: **success, no issues found in 6 source files**.
- `python3 scripts/postdelete_execution_readiness.py --check`: package current; no rehearsal run.
- `python3 scripts/post_delete_cascade.py --check`: every cascaded artifact current.
- `python3 scripts/owner_publication_cascade.py --check`: every artifact current in dependency order.
- `python3 scripts/w20_integration_audit.py --check` and `python3 scripts/w21_integration_audit.py --check`: both current.
- `python3 scripts/postdelete_negative_evidence.py --check`: wave-21 negative evidence pinned beside wave-19; no interrupted attempt, retake or close claimed.
- `make check-waiver-interruption-evidence` and `make check-w21-waiver-interruption-evidence`: all interruption classifications current.

### Broader offline gates

- `make check-evidence-archive`: passed after the generated HANDOFF status retake; every object under `docs/archive/objects/` is its digest, waves 5-21 closed as records, and the archive honestly says it predates this wave-22 integration.
- `make privacy-gate secret-scan check-frozen check-stale-prose check-prose-figures check-registered-boundaries check-ci-workflow check-close-chain check-postdelete-negative-evidence check-waiver-interruption-evidence check-w21-waiver-interruption-evidence check-postrepair-snapshot-rehearsal`: passed.
- `make check-deterministic`: **passed**: 21 generators reproduce committed bytes byte-for-byte; the h6 prediction replay agrees exactly within stated tolerances. The gate correctly prints the remaining scope limit: `h2-replay-S10k-U`, `h2-replay-S10k-S` and `dinov2-reextraction` were not run.
- `make check-reproduction`: **passed**: 20 offline steps regenerate the committed files byte-for-byte, including the expected `card` exit-1 negative-result behavior.

A first deterministic run was started before the reconciliation commit and refused only because `docs/HANDOFF.md` was still uncommitted relative to the then-current HEAD. After committing, `make check-coverage-caveat` passed independently and the full deterministic gate was rerun cleanly; the passing result above is the clean final-tree result.

## Heavyweight evidence and why the close stopped

The accepted heavy lane executed the full post-delete rehearsal retake at worker-lane commit `6af3dc85abfbafb5399564a43f117cf9eebb8489`. It reached completion: `docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json:304-305` records `all_ok: false` and `validate_ran: true`. This is therefore neither an interruption nor a harness refusal. It is completed negative evidence.

The important failure classes are inside the preserved record and log:

- `apply-removal after the deletion` failed the harness's exact changed-file shape at `postdelete-failed-6af3dc85abfb-20261207T023654Z.json:149` because the post-delete readiness markdown regenerated byte-identically and therefore did not appear in `git status` even though the cascade checker passed.
- `post-delete cascade` failed the same shape rule at line 212: the cascade itself reported every artifact current, but not every declared output path appeared as a moved file.
- `make -k validate` failed at line 271. In that worker environment it also contained torch/transformers import failures; those rows are environment-dependent and are not overread as scientific-content defects. Independently, `tests/test_w20_integration_audit.py` failed inside the post-removal tree because the strict-ledger/audit state recomputed differently there. That is a real repair-forward item, not a successful rehearsal.

Because the run does not hold, no runbook rehearsal, waiver-owner package retake, publication snapshot, owner-dossier close retake, privacy absence record, paper stamp or close record was lawfully executed afterward. The integration preserves the negative evidence instead of converting it into success.

## Hosted validation state

The exact wave-21 final head remains red in hosted run `47716097675`; that fact is immutable historical evidence and is now ledgered. The first preservation run `47710021766` is likewise red and ledgered.

The wave-22 push at `186e405d145f3f3b142ad2335094414f607b0d23` started hosted validate run `47742503708` at 2026-12-07T03:27:23Z. As of the exact GitHub observation at 2026-12-07T03:32:47Z, the run was completed with conclusion **failure** (updated 2026-12-07T03:30:42Z). The `validate` and `space` jobs failed; `history` succeeded. This is red exact-head evidence, not validation green.

The exact hosted validation-log artifact `validation-log-186e405d145f3f3b142ad2335094414f607b0d23` has zip sha256 `99dcc2275642b6c9b4fba63140662b9be87c5877b5db174019b0c0911c182519` (artifact `16025959894`). Its `validate.log` starts at head `186e405d145f3f3b142ad2335094414f607b0d23` with a clean work tree. Privacy, secret-scan, frozen-input, workflow and CI-observation gates pass in that log, then `check-ci-runs-status` refuses because the committed run record still describes wave 21 and predates this integration. `make validate` therefore stops at that early gate with `validation-log-v2 rc=2`; the hosted run supplies no evidence about the later test, typecheck, deterministic or reproduction gates at this head. The `space` job independently fails `check_space_build` because the committed HF plan pins older Space statistics and a different Node/npm build environment. Both failure classes are expected close-order currency debt, but the run is still red and must be ledgered in the lawful record/ledger phase.

## Known red/stale state deliberately not repaired out of order

The following commands were run to classify, not hide, remaining redness:

- `python3 scripts/ci_red_history.py --check --strict` exits 1. The strict ledger horizon is still the wave-21 observation at `451b270679a9`; 20 commits after it are more than run-record changes, and the run record does not yet name `hillclimb/w22-integrated-vernier`. This is expected close-order debt, not a reason to rewrite history.
- `python3 scripts/snapshot_freshness.py` exits 1: the dated availability/HF snapshots still observe `space/public/data/stats.json` at `530cf1b012df`, while the integrated tree is far past that commit. Retaking those snapshots before a correct close-order content head would be exactly the false fixed point the snapshot lane correctly refused.
- `python3 scripts/check_release_metadata.py` exits 1 for the same stale availability snapshot.
- `python3 scripts/close_chain.py status` exits 1, reports 9 records not of this checkout, and names `post-delete-rehearsal` as the next phase. It correctly refuses to continue automatically.

## What was not run

- No full `make validate` or full pytest suite was run in this integration session. The decisive existing heavyweight evidence is the completed negative post-delete rehearsal, and the reused lightweight Python environment lacks the torch/transformers dependency surface needed for a meaningful heavyweight validation rerun. Repeating a broad suite in that environment would manufacture environmental redness rather than repair the exposed content defects.
- No new post-delete rehearsal, runbook rehearsal, mutation fuzz, multi-clone reproduction, torch/model job, h2 raw-corpus replay or DINOv2 re-extraction was run.
- No network snapshot retake, HF upload, release publication, external deposit, tag, pull-request or arXiv action was performed.

## Remaining obligations, in lawful order

1. Repair forward from the completed negative rehearsal: the post-removal file/cascade shape mismatch and the wave-20 integration-audit mismatch inside the post-removal tree must be addressed deliberately, with tests and a decision record if the cascade contract changes.
2. Only after that repair, retake the full post-delete rehearsal at the then-current integration content head. If it fails again, preserve negative evidence and stop again; if it holds, commit exactly the two followup files.
3. Then execute the runbook rehearsal and waiver-owner package in the order encoded by `scripts/close_chain.py`.
4. Observe, archive and ledger hosted run `47742503708` as red in the lawful record/ledger phase. Its early `check-ci-runs-status` and Space snapshot/plan failures are close-order debt, not a green or close signal.
5. Retake snapshots only after correct pushed content, then continuity, owner dossier, strict red ledger, ledger-dependent artifacts, privacy absence, paper stamp, candidate pushes and close record in close order.
6. Keep owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv and close questions **NOT DECIDED** unless the operator decides them through the prescribed process.

## Bottom line

Seven valid checkpoints are integrated; three lanes are rejected as duplicates or empty/blocked. The integration repairs the verifier's substantive fixture/cascade defect, harvests the interrupted rehearsal as interruption evidence, ledgers the wave-21 red hosted runs, pins and composes negative evidence, executes and preserves a completed negative post-delete rehearsal, and reconciles duplicate interruption evidence into one stronger readiness contract. Frozen inputs remain untouched, privacy/secret gates pass, offline deterministic artifacts reproduce byte-for-byte, and the branch is pushed at `186e405d145f3f3b142ad2335094414f607b0d23`.

This is a sound procedural integration, not a close. As of the exact GitHub observation at 2026-12-07T03:32:47Z the wave-22 hosted run is completed red, the strict ledger cannot yet cover the new head, snapshots are deliberately stale, and the completed negative rehearsal exposes repair-forward defects that must be fixed before any further lawful close-order execution.
