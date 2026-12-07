# vernier wave-21 integration — independent verification

**Verdict: `needs-fix`, not rejection.**

The wave-21 integration branch is real, pushed, correctly based on wave 20, and materially better than its base. The registered-boundary downstream evidence has been retaken, the wave-20 red runs are archived and ledgered, the wave-19 negative rehearsal is composed into the close evidence, the owner/post-delete generated cascade has a real dependency-aware fixed point, report/date provenance is much better, full strict typing passes, and the deterministic/offline scientific-artifact gates reproduce the committed bytes at the exact head. Frozen scientific inputs were not touched, and I found no secret, private-data, publication, tag, pull-request or arXiv action.

It is still not ready. The exact final head `57f460fb3a802855eb807810be62fdbbe6125ee1` has completed hosted validation and it is red: run `47716097675` finished `completed/failure`, with **12 failed, 3983 passed, 9 skipped, 6 errors** in the validate job. The first preservation head also completed red. More importantly, part of the final red set is not merely the disclosed waiver/snapshot currency cascade: the new post-delete cascade requires `scripts/waiver_rule_decision.py` in the readiness dependency closure, while the waiver test fixtures do not copy that non-imported entry point into their scratch repositories. I reproduced that substantive fixture/cascade failure locally. Finally, the second full post-delete rehearsal that the integration report said was running is no longer running and left no completion evidence; the strict red ledger refuses the integration tail and neither wave-21 hosted red run is ledgered. None of this is hidden by the integration report, but it is not complete.

## 1. Harvest before rerun

The verifier directory did not exist at the start, so there was no prior verifier checkout, process or log to harvest. I created a fresh clone at `/home/ubuntu/repos/w21-shared-work/vernier-verifier`, then fetched the wave-20 base and wave-21 integration refs from origin. The clone inherited an `objects/info/alternates` pointer to the shared bare mirror from the local source clone; I therefore did not treat the mirror as complete or authoritative. Content identity was fixed by exact commit hashes against origin, not by the mirror.

Before running checks I inspected the integration machine state rather than restarting broad validation:

- No `history_waiver_followup` process, no pytest for the wave-21 rehearsal, and neither reported PID `1386636` nor `1419920` existed when verification began. The only very high-CPU validation processes visible belonged to unrelated contabench work.
- `/tmp/w21-preflight3.out` is real and records the clean-tree preflight at `57f460fb3a80` as **GO (partial)**; the partiality is exactly that no baseline probe was requested.
- `/tmp/w21-followup-rehearsal-second.out` exists but is empty and has not been updated since launch time.
- `/tmp/w21-waiver-preflight3.log`, the `--keep-log` path printed by the preflight and named in the integration report, does not exist.
- The scratch rehearsal directory `/tmp/vernier-waiver-removal-n2n17uwb` does exist. Its scratch clone reached post-removal commit `5c663d2d892dadb09c98e167d2f66e6454dbb8de` (`secret-scan: remove the history waiver; its branch is deleted`), and its `.git/index` was still being touched at 00:01:40 UTC, but there is no completed validate log, no rewritten followup record in the integration tree, no final stdout line, and no live process.
- This matters because `scripts/history_waiver_followup.py` writes the keep-log only after the `make -k validate` child returns (`scripts/history_waiver_followup.py:541-545`) and writes the followup record only after `rehearse_removal` returns (`scripts/history_waiver_followup.py:1007-1011`). The present state is therefore interrupted/incomplete evidence, not a completed positive or negative rehearsal.
- The first rehearsal validate log `/tmp/w21-waiver-rehearsal-validate.log` is complete and its sha256 `ef359416374659e411de725fb2985465207556e45341b6452371ea1113edf9a9` exactly equals the `log_sha256` in the preserved wave-21 negative record.

Because both wave-21 pushes already had completed hosted validation artifacts, I did not rerun `make validate`. I ran narrower and serialization-aware local gates instead. I also started one optional broader pytest batch over already-hosted-covered repair classes, stopped it after 33 tests as redundant with the completed exact-head hosted run, and used none of it as evidence; the work tree stayed clean.

Verifier check logs are under `/tmp/w21-verifier-checks/`.

## 2. Repository, branch, diff, checkpoints and authorship

The branch exists exactly as claimed:

- verifier checkout: `/home/ubuntu/repos/w21-shared-work/vernier-verifier`
- local head: `57f460fb3a802855eb807810be62fdbbe6125ee1`
- remote `origin/hillclimb/w21-integrated-vernier`: the same sha
- base `origin/hillclimb/w20-integrated-vernier`: `8104946be5b91b0400ca157ff956a7d3e8ae935b`

Against the wave-20 base there are 46 commits, exactly 9 merge commits, 96 files changed, 17,547 insertions and 5,682 deletions. Every accepted worker head named in the integration report is an ancestor of the final head. The rejected lane `hillclimb/w21/vernier-hosted-25failure-cluster-repair` at `6b783a0b54144f104cde7d16c80542fe8ea6b65a` is not an ancestor.

I inspected the rejected lane. It has only two commits and touches the same registered-boundary downstream evidence, wave-20 red-run ledger/run record, close-chain negative-evidence composition, owner dossier, readiness package and snapshot-claims classification already covered more completely by accepted specialized lanes. It does not contain the missing heavyweight rehearsal or close-order execution. The rejection rationale is therefore credible.

Commit authorship in the integration range is Caio's normal repository identity. I found no Co-authored-by, generated-by, Claude or Devin attribution lines.

`git diff --check` still reports trailing whitespace in content-addressed archived logs. As in wave 20, those are byte-preserved evidence objects, not a hygiene defect; normalizing them would falsify evidence.

## 3. Frozen inputs, privacy, secrets and scientific boundary

Frozen compliance passes at the exact final head, not merely earlier in the integration sequence:

- The diff from `8104946be5b91b0400ca157ff956a7d3e8ae935b` is empty for `docs/PRE-REGISTRATION.md`, `docs/PREREG-V2.md`, `docs/PREREG-V2.md.sha256`, `docs/RUBRIC.md`, `data/membership/`, including `data/membership/G200-*.json`, `data/labels/`, and `release/FROZEN-INPUTS.sha256`.
- A direct diff over every path in `docs/FROZEN.sha256` is empty.
- `make check-frozen` passes: 25 frozen files byte-match and 21 frozen input files byte-match.

The scientific boundary is intact. The diff contains no change under `data/`, `results/`, `eval/`, `paper/`, `README.md` or `src/`. The only scientific-adjacent generated artifact moved is `space/public/data/stats.json`, whose counts moved from 282/2838 to 291/2893. Independently applying the generator's recursive counting rule gives exactly 291 `## D` headings and 2893 test functions.

Privacy and secrets posture is good at the final tree:

- `docs/private/` is absent.
- No exact `.env` or arXiv path is tracked.
- `make privacy-gate` passes, with the disclosed limitation that absent private content gives the comparison nothing to compare.
- Current-tree `secret-scan` passes over 963 tracked text files against 11 rules.
- `python3 scripts/secret_scan.py --history` also passes: 5480 text blobs in branch-reachable history scanned and no credential-shaped string found.
- `.env.example` remains placeholder text, not a credential.

No publication action is visible. No tag contains the final head, `git ls-remote origin 'refs/pull/*'` is empty, and no wave-21 or new paper tag is present. `docs/HF-PUBLISH-PLAN.json` has `uploaded: false` and `credential_present: false`; `docs/AVAILABILITY.md` still says `paper-v2.1` is not deposited and has no uploaded release files.

Scientific framing remains honest. D283-D291 are all explicitly procedural/post hoc, say frozen inputs and scientific records did not change, and leave owner/waiver/held-run/publication/close questions undecided. The owner dossier still has `decided: no`; the publication-state evidence still says the cited version is not deposited.

## 4. Positive checks independently reproduced at the exact final head

The following passed in the verifier clone at `57f460fb3a802855eb807810be62fdbbe6125ee1`:

- `python3 scripts/post_delete_cascade.py --check` — every cascaded artifact current.
- `python3 scripts/owner_publication_cascade.py --check` — every artifact current in dependency order.
- `python3 scripts/w20_integration_audit.py --check` — current.
- `python3 scripts/close_verifier_adversarial_audit.py --check` — packet current, zero open procedural items in that audit's narrow wave-16-close scope, no owner decision or close claimed.
- `make check-postdelete-execution-readiness` — package current; no rehearsal run claimed.
- Focused pytest over `tests/test_w20_integration_audit.py`, `tests/test_post_delete_cascade.py`, and `tests/test_owner_publication_cascade.py` — **27 passed in 46.32 seconds**.
- Focused strict mypy over the four files named in the integration report — clean.
- Full `make typecheck` — **Success: no issues found in 378 source files**. This is stronger than the integration report's focused four-file claim and closes the hole left because hosted validation stops before the typecheck prerequisite.
- `make privacy-gate secret-scan check-frozen check-stale-prose check-prose-figures check-registered-boundaries check-evidence-archive` — all passed. In particular, prose-figure control agrees for 133 pins, 22 exact cells, 182 paper macros, 75 anchored phrases and all 576 typed paper numbers; registered-boundary locks and post-hoc boundary separation pass; evidence archive passes with 198 objects and waves 5-20 closed.
- `make integration-report-finalization` — the wave-20 date correction and machine-final replacement report are current and exact-evidence backed.
- `scripts/integration_report_wording.py --lint-report /home/ubuntu/repos/hillclimb-notes/w21-reports/vernier-integration.md` — no imprecise or contradicted hosted-run wording detected.
- `make check-postrepair-snapshot-rehearsal check-waiver-interruption-evidence check-postdelete-negative-evidence` — all pass. The wave-20 interruption is classified as interruption evidence only; the completed wave-19 negative evidence remains visibly `DOES NOT HOLD`.
- `make check-deterministic` — 21 generators reproduce committed bytes byte-for-byte; the h6 prediction replay agrees exactly within tolerances; `h2-replay-S10k-U`, `h2-replay-S10k-S` and `dinov2-reextraction` are explicitly reported as not run.
- `make check-reproduction` — 20 offline steps regenerate committed files byte-for-byte, including the expected `card` exit-1 negative-result behavior.

I also verified the claimed byte preservation of the first wave-21 negative rehearsal: the current `docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.{json,md}` are byte-identical to the negative canonical `docs/HISTORY-WAIVER-FOLLOWUP.{json,md}` as committed at `21d6d4d` (sha256 `20c50c9642...` and `a7652c762f...` respectively). The live canonical files differ again, as intended.

## 5. Hosted validation evidence independently verified

Using the GitHub API, not merely the integration report:

- run `47710021766`: `completed/failure`, head `6469fa7840d6bdb78c087f94a07c99e7e6a60634`, created 2026-12-06T22:25:38Z, updated 22:56:34Z;
- run `47716097675`: `completed/failure`, head `57f460fb3a802855eb807810be62fdbbe6125ee1`, created 2026-12-06T23:25:11Z, updated 23:56:47Z.

For both runs, `history` succeeded while `validate` and `space` failed.

I downloaded the validation-log artifacts directly. The final-head artifact `validation-log-57f460fb3a802855eb807810be62fdbbe6125ee1` has zip sha256 exactly `23258519e71f1f2734bbc2d759a9473933d5876a6d031878f487aea10cbf7898`; `validate.log` is 73,108 bytes, starts at head `57f460fb3a802855eb807810be62fdbbe6125ee1` with a clean work tree and ends `validation-log-v2 rc=2` after **12 failed, 3983 passed, 9 skipped, 6 errors**. The first artifact for `6469fa7` has zip sha256 `41f9a34a681320ec6659819e84276ae60769ee3f811918c63e62628bbdc6b95b` and records **12 failed, 3989 passed, 9 skipped**.

The first run's failing test files were:

- `test_check_release_metadata.py`
- `test_close_verifier_adversarial_audit.py`
- `test_heldrun_rehearsal_execution_readiness.py`
- `test_hf_publish.py`
- `test_history_waiver_followup.py`
- `test_history_waiver_owner.py`
- `test_snapshot_freshness.py`
- `test_validation_log_hosted_artifact.py`

The final run's failing files are:

- `test_check_release_metadata.py`
- `test_hf_publish.py`
- `test_history_waiver_cleanup.py`
- `test_history_waiver_followup.py`
- `test_history_waiver_owner.py`
- `test_snapshot_freshness.py`

with all six errors in `test_history_waiver_owner.py` setup.

This comparison supports real repair: the validation-log artifact exact-list failure, held-run readiness staleness and close-audit staleness visible in the first run are absent from the final run. Boundary adoption/survivor/fuzz, close-chain, snapshot-claims and owner-dossier tests are also absent from the final failure and error lists in the exact hosted run. But the final run remains red and includes a new substantive cascade/fixture defect described below.

Because `Makefile:454` orders `test` before `typecheck`, prose gates and deterministic/reproduction gates, hosted `make validate` stops at the failing test target and does not supply evidence for those later positive gates. That is why the locally reproduced full typecheck, prose and reproducibility results above matter; they do not make the hosted run green.

## 6. Blocking finding B1 — the exact integration head is hosted-red and cannot be accepted as ready

This is the simplest and decisive blocker. The final pushed head's own newest hosted run completed failure. The integration report does not greenwash it, but a red exact head cannot receive a ready verdict.

The red state is not a small cosmetic failure. Even setting aside the expected stale availability/HF snapshots, the validate job includes failing waiver cleanup/followup/owner tests and six owner-test setup errors. Close-chain status independently reports 8 records not of the checkout and names `post-delete-rehearsal` as the next step, followed by runbook rehearsal, owner package, snapshots, owner dossier, run record, red ledger, privacy absence, paper stamp, pushes and close-record steps.

## 7. Blocking finding B2 — part of the final red set is a substantive cascade/fixture composition defect, not merely rehearsal currency

The integration report says the final failing files are confined to “still-unrehearsed waiver/snapshot currency classes” (`vernier-integration.md:57`). That is not accurate at test-cause granularity.

The new cascade correctly makes post-delete execution readiness a cascaded artifact. The readiness input contract says both `scripts/postdelete_execution_readiness.py` and `scripts/waiver_rule_decision.py` are dependency entry points (`scripts/postdelete_readiness_inputs.py:30-33`) and raises `FileNotFoundError` when an entry point is absent (`scripts/postdelete_readiness_inputs.py:80-82`). The waiver fixtures copy scripts by following Python imports (`tests/test_history_waiver_cleanup.py:78-99`), but `waiver_rule_decision.py` is an operator entry point, not an import of the cascade. The owner-cascade fixture copies only `owner_decision_dossier.py`, `post_delete_cascade.py` and `validation_log.py` (`tests/test_history_waiver_followup.py:146-158`); the owner fixture then depends on a rehearsal built in that incomplete scratch repository (`tests/test_history_waiver_owner.py:112-129`).

I reproduced the failure locally at the exact final head:

```text
tests/test_history_waiver_cleanup.py::test_apply_removal_refuses_before_the_deletion_and_edits_after_it FAILED
tests/test_history_waiver_followup.py::test_the_post_delete_path_runs_end_to_end_on_a_scratch_remote_and_leaves_the_repository_alone FAILED
2 failed in 6.62s
```

The first is exactly `FileNotFoundError: dependency entry point is missing: scripts/waiver_rule_decision.py`. The hosted final log shows the same root cause in the followup test's post-delete cascade step, and the six `test_history_waiver_owner.py` setup errors occur because the fixture's rehearsal is not `all_ok`.

This is not repaired merely by running the real post-delete rehearsal or retaking the dated snapshots. Either the scratch fixture must copy the complete dependency contract (at least the non-imported `waiver_rule_decision.py` entry point), or the cascade/readiness contract must deliberately change with tests and a decision record. As integrated, the branch cannot become green solely through the close-order rehearsal the report describes.

## 8. Blocking finding B3 — close-order execution and strict red evidence remain incomplete

This is disclosed, but it remains blocking:

1. The first full wave-21 post-delete rehearsal is real completed negative evidence at intermediate head `6469fa7840d6bdb78c087f94a07c99e7e6a60634`: `12 failed, 3972 passed, 26 skipped` in the post-removal validate step, with substantive close-audit/held-readiness/owner-cascade/validation-artifact/w20-audit failures and `docs/POSTDELETE-EXECUTION-READINESS.json` rewritten during validation. It cannot count as success.
2. The second full post-delete rehearsal at final head has no completion evidence. As detailed in §1, there is no keep-log, empty stdout, no live process and no rewritten record. It must be harvested/classified as another interrupted attempt before any future retake.
3. `make check-ci-red-history STRICT=1` fails with rc=2. The ledger horizon is the observation at `5a7c28883b28`; 41 commits after it are more than run-record changes, the run record still names wave-20 head `8104946be5b9`, and neither wave-21 run `47710021766` nor `47716097675` appears in `docs/CI-RED-HISTORY.json` or `docs/CI-RUNS.json`.
4. Snapshot freshness still fails because `space/public/data/stats.json` changed after the wave-20 snapshot commit. That is expected in the disclosed close order, but it is not repaired.
5. The runbook rehearsal, waiver owner package retake, post-snapshot owner dossier retake, privacy absence, paper stamp and close record all remain future work.

The integration report's remaining-obligations section is honest about this shape. The problem is completion, not concealment.

## 9. Wave-20 numbered nonblocking findings: disposition

The wave-20 verifier's nonblocking items (`/home/ubuntu/repos/hillclimb-notes/w20-reports/vernier-verifier.md:212-234`) were honestly addressed or intentionally preserved as follows:

| wave-20 item | wave-21 disposition |
|---|---|
| N1 — integration report draft and claims not commit-scoped | **Addressed for wave 20, deliberately incomplete for wave 21.** The machine-final wave-20 replacement is exact-run/evidence backed and its finalization control passes. The wave-21 report is explicitly an incomplete preservation checkpoint and passes the hosted-run wording linter. |
| N2 — wrong/future decision dates | **Addressed.** D272/D278 have a machine-current correction artifact; new D283-D291 are all dated 2026-12-06 UTC, matching the integration commits. |
| N3 — in-progress wording control still refused the report | **Addressed as a control and intentionally precise in substance.** The w21 report passes the linter. The w20 machine-final report preserves the “initially in progress” parenthetical only inside a clearly dated, completed-run sentence and explains that boundary. |
| N4 — bare mirror intentionally behind | **Intentionally preserved.** `/home/ubuntu/repos/w21-shared-work/vernier.git` has the wave-20 ref but neither the wave-21 ref nor the wave-21 head object. This matches the long-standing decision not to mutate mirrors as evidence, but the mirror is not a complete replica. |
| N5 — archived-evidence whitespace noise | **Intentionally preserved.** The whitespace is inside byte-preserved archive objects. |
| N6 — deterministic/reproduction gates are strong but not total scientific replication | **Still intentionally limited.** At final head they pass, but still do not rerun the expensive h2 raw-corpus replays or DINOv2 feature extraction; the limitation is printed rather than hidden. |

## 10. Are the nine accepted checkpoints real improvements?

Yes, although several are deliberately partial procedural improvements rather than completed close work:

| checkpoint | assessment |
|---|---|
| registered-boundary downstream cascade repair | **Real.** The current gate sha `89541b1af8...` is the digest carried by the fuzz, adoption and survivor artifacts; the stale pre-repair digest is absent; the post-second-lists sentinel is updated under D283; registered-boundary checks pass. |
| wave-20 red-run ledger/archive completion | **Real for wave 20.** Runs `47684720018` and `47685294283` are present in the run record and red ledger, the wave-20 archive closes, and the hosted validation-log artifact is accreted rather than rewritten. It does not cover wave-21 runs. |
| strict red-ledger close-chain tail | **Real design improvement, incomplete execution.** `scripts/close_chain.py:335-338` now requires whole-listing observation plus strict checking rather than an offline ledger rewrite alone. At the current head strict checking correctly refuses because execution has not yet reached that phase. |
| waiver followup/runbook close-order packaging | **Real packaging, no successful execution.** Interruption evidence and readiness controls pass, but the actual first retake was negative at an intermediate head and the second is incomplete. |
| owner/postdelete/publication currency | **Real static fixed point, with a new fixture defect.** Both cascade checkers pass at the final tree, but widening the scratch cascade exposed the missing fixture dependency now blocking waiver tests. |
| integration-report finalization/dates/wording | **Real.** Date provenance, machine-final replacement and w21 report linting all pass. |
| post-repair snapshot fixed-point rehearsal | **Real as a scratch rehearsal, deliberately not a real snapshot.** Its check passes; no real final-branch snapshot fixed point is claimed or present. |
| adversarial wave-20 integration audit | **Real and honest.** The w20 audit is current and still openly carries `B4:red-tail-and-operational-cascade-incomplete`. The separate close-verifier audit's “zero open items” is true only in its narrower wave-16-close scope. |
| negative-evidence composition | **Real for wave 19.** The w19 negative record is now in `WAIVER_OWNER_EVIDENCE` (`scripts/close_chain.py:79-89`) and classified as negative evidence in snapshot claims. The wave-21 negative record is byte-preserved but not yet equally composed/pinned; see N1 below. |

Thus accepting nine checkpoints was procedurally accurate and produced real forward repair. It did not produce a close-ready integration.

## 11. Integration-report claim audit

Accurate or supported:

- branch, base, head, nine accepted/one rejected checkpoint accounting;
- frozen diff and no owner/close decision claims;
- 27 focused tests and focused mypy;
- cascade/audit/readiness static checks;
- both hosted runs red, with correct exact heads and final artifact sha;
- first rehearsal negative evidence preserved byte-for-byte;
- clean-tree second-rehearsal preflight GO (partial);
- no final green validation and no close claim.

Imprecise or requiring correction in the next report:

1. The final-failure taxonomy is too forgiving. The failing files are not all mere currency: `test_history_waiver_cleanup.py`, part of `test_history_waiver_followup.py`, and the six owner setup errors include the deterministic cascade/fixture dependency defect in B2.
2. The first-run paragraph (`vernier-integration.md:55`) appears to conflate hosted-run failures with the separate post-removal rehearsal failure classes. The first hosted artifact did not fail in `test_post_delete_cascade.py` or `test_w20_integration_audit.py`; those classes appear in the first post-delete rehearsal record, not in the hosted validate artifact.
3. The sentence saying the second rehearsal was still running was time-bound and passed the wording linter, so it was not dishonest when written. It is now stale operational state: the process is gone without a completion artifact. The next report must harvest that interruption explicitly rather than repeat or silently drop it.

## 12. Nonblocking findings

### N1 — wave-21 negative evidence is preserved but not yet mechanically composed like wave-19 negative evidence

The w21 negative markdown is classified in `scripts/snapshot_claims.py:91-93`, and I verified byte preservation from git. But the w21 JSON is not in `WAIVER_OWNER_EVIDENCE` (`scripts/close_chain.py:79-89`) or the owner package evidence tuple (`scripts/waiver_owner_decision_package.py:60`), and no dedicated control pins its current bytes the way `make check-postdelete-negative-evidence` pins wave-19 evidence. This may be appropriate while close-order execution is incomplete, but before an owner decision or close it should either be composed deliberately or the narrower scope should be documented.

### N2 — the shared bare mirror remains intentionally incomplete

The mirror has wave-20 but not wave-21. This is transparent debt under the repository's mirror policy, not concealment. It must not be used as a complete integration replica.

### N3 — byte-preserved archives keep generic whitespace checks noisy

This is legitimate evidence preservation, not a defect. A generic `git diff --check` remains noisy unless scoped.

### N4 — reproducibility evidence is strong but scoped

The deterministic and reproduction gates pass at exact head, but they do not rerun the h2 raw-corpus draws or DINOv2 feature extraction. That limitation is printed in the gate output and must remain in any reproduction claim.

### N5 — verifier-clone object provenance is shared, though content identity is exact

The verifier clone inherited an alternates pointer to the shared bare object store. Since the exact head and base were verified against origin and content is hash-addressed, this does not weaken the substantive findings; it is nevertheless not a physically independent object replica.

## 13. Required next fixes before a ready verdict

Minimum credible sequence:

1. Fix the cascade/fixture composition defect before any more full rehearsal: either copy the complete dependency entry-point contract into the waiver scratch fixtures or deliberately narrow/change the readiness dependency contract through the decision-controlled path. Add regression evidence that the fixture failure class is gone.
2. Harvest the second wave-21 rehearsal as interruption evidence: preserve the empty stdout, absence of the keep-log, scratch state and process disappearance according to the interruption-evidence rules; do not call it negative or positive completion.
3. Only after the fixture/cascade repair, rerun the full post-delete rehearsal at the then-current content head. If it fails, preserve it as negative evidence and repair forward; if it holds, commit exactly the two followup files and proceed to runbook rehearsal in close order.
4. Retake runbook rehearsal, waiver owner package, owner/publication cascade artifacts, snapshots only after correct pushed content, continuity and owner dossier in the order encoded by `scripts/close_chain.py`.
5. Observe, archive and ledger wave-21 runs `47710021766` and `47716097675` as red, plus any further red run, and make `STRICT=1 make check-ci-red-history` pass at the appropriate pre-push horizon.
6. Update the integration report's failure taxonomy and first-run/rehearsal attribution.
7. Decide deliberately whether/how the wave-21 negative evidence joins owner/close-chain evidence.
8. Push the eventual candidate and obtain a completed exact-head hosted validation. A green validate job, or a rigorously process-accepted red one, is required before any close claim.

## 14. Bottom line

This is not a reject case. The integration is coherent, honestly marked incomplete, frozen-input clean, privacy clean, scientifically scoped, type-correct, and much stronger than wave 20 in generated-evidence accounting and artifact reproducibility. Several accepted checkpoints are real improvements.

It is also clearly not ready. The exact final head is hosted-red; part of that redness is a real cascade/fixture defect misclassified as mere currency; the decisive post-delete rehearsal remains without completion evidence; wave-21 red evidence is not yet ledgered; and the strict close chain correctly refuses to close. The correct disposition is **needs-fix**.

At the time of writing, the verifier checkout is clean at exact head `57f460fb3a802855eb807810be62fdbbe6125ee1`.
