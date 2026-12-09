# History waiver: what the cleanup report left open, observed

<!-- Rendered by scripts/history_waiver_followup.py from docs/HISTORY-WAIVER-FOLLOWUP.json. Do not edit: tests/test_history_waiver_followup.py fails if this file is not that rendering. -->

`docs/HISTORY-WAIVER-CLEANUP.md` ends with what it does not establish. This page takes three of those items: the hand-merged lines it listed and did not judge, what GitHub says beyond a ref listing, and what `make validate` says about the tree that `make waiver-removal` leaves. No branch was deleted and no history was rewritten to produce it; the deletion is still the owner's (`docs/HISTORY-WAIVER-CLEANUP.md`, step 3).

## 1. The hand-merged Makefile, judged by rule

Computed against commit `1d0506193f992199d44956d33ca5f75cd8bfdec5`. The cleanup report compares lines; a line that was reworded at `HEAD` counts there as absent. This compares rules: a target the branch defined must be defined at `HEAD`, and a prerequisite the branch gave a target must still be one of that target's.

`Makefile` on `hillclimb/w1/vernier-artifact-release` (`6fc2a3ae0a2e`):

| | Count | Missing at `HEAD` |
|---|---|---|
| Targets the branch defined: `check-frozen`, `release`, `release-verify` | 3 | none |
| Prerequisites the branch added: `.PHONY: check-frozen`, `.PHONY: release`, `.PHONY: release-verify`, `validate: check-frozen` | 4 | none |

Every rule the branch added to a hand-merged Makefile is at `HEAD`: yes.

Limit: rules only. Help text after `##` and comments are not compared, and a recipe is compared by the cleanup report's line check, not here.

Held to the checkout: `make validate` re-makes the judgement from the recorded tip in any clone that holds the branch's commits — the judgement is of commit contents, not of which refs a clone happens to hold — and fails if the table above is not what it finds, if a ref of the clone reaches the waived blob at a tip the record does not judge, or if the commit named above is not in `HEAD`'s history (D156).

## 2. GitHub, beyond the ref listing

GitHub's REST API for https://github.com/caiotheodoro/vernier at 2026-12-01T11:37:52Z (authenticated), compared with the clone at commit `1d0506193f992199d44956d33ca5f75cd8bfdec5`. The repository is public; its default branch is `main`.

| Check | Holds | Observed |
|---|---|---|
| The API answered every repository-level request | yes | status 200 |
| No fork | yes | 0 listed; `forks_count` 0 |
| No pull request, open or closed, and no `refs/pull/*` | yes | 0 listed; 0 of 68 refs in `git ls-remote` |
| The branch's tip on GitHub is the tip the evidence was computed for | yes | `6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351` |
| That tip is the head of no other branch | yes | `hillclimb/w1/vernier-artifact-release` |
| The branch is not protected, so the deletion in step 3 is not refused for that | yes | protected: false |
| GitHub's comparison of `HEAD` with the branch agrees with the clone's | yes | below |

`compare/1d0506193f99...6fc2a3ae0a2e`: ahead by 2, behind by 286, merge base `b08d4fa83c33b95534af2bfad3a230e0f064a9a3`, 6 files. The clone: 2 commits `HEAD` lacks, merge base `b08d4fa83c33b95534af2bfad3a230e0f064a9a3`, 6 paths. Commit ids, merge base, and the blob id of every file are the same in both. Pull requests holding the tip: 0.

Blob `6369911b794d47a14b1fc47b3594b9a0767d5f87`: served by the API now: yes (11851 bytes reported, 11851 in the clone). It is expected to be served while the branch exists; ask again after the deletion.

Limits. The API lists public forks and the pull requests of this repository. It does not list a clone on someone's disk, a mirror on another host, or a private copy. It says nothing about how long GitHub serves an unreferenced commit by id after a branch is deleted. One reading, dated; a fork or a pull request opened afterwards is not in it, so step 1 of the runbook reads it again.

Held to the checkout, in part: what GitHub answered cannot be asked again offline. The clone's half of the comparison can: `make validate`, in a clone that holds the branch, fails if the merge base, the commits `HEAD` lacks or the number of paths is no longer what is written above, or if the commit named above is not in `HEAD`'s history (D156).

## 3. The whole post-delete path, rehearsed

Run at 2026-12-09T07:42:57Z on commit `25f8e6519f7cc8f7f26306629bb53dc2812d1ce3` (work tree clean: yes), Python 3.11.18, by `scripts/history_waiver_followup.py rehearse-removal`. A scratch bare repository stood for the remote, with 314 refs: every ref of the clone, and one more for the commit under test. A clone of it stood for the owner's. Deleted, on the scratch remote only: `hillclimb/w1/vernier-artifact-release`. The steps are the runbook's 3 to 5.

| Step | Expected | Observed | OK |
|---|---|---|---|
| the conditional snapshot test files on the commit itself, before the removal (carried forward; not run here) | the run ends as a pytest run ends, fails in no file but those asked, and leaves the scratch clone unchanged; whether each fails is the observation D211's rule reads, and either answer is as expected | `{"asked": ["tests/test_hf_dry_run.py"], "exit": 0, "pytest": ["23 passed, 1 skipped"], "test_files_failed": [], "log_sha256": "6eb84a8dead19d0a99505bea209594c04e8045e338f722edf8828d7633b2ecdf", "changed": []}` | yes |
| apply-removal while the branch exists | exit 1, REFUSING, no file changed | `{"exit": 1, "changed": []}` | yes |
| branch deleted on the scratch remote, scratch clone fetched with --prune | no ref of the clone reaches a waived blob | `[]` | yes |
| apply-removal after the deletion | exit 0; every removal-edit file changes, no unrelated file changes, and a cascade output is moved exactly when its bytes differ | `{"exit": 0, "changed": ["docs/DECISIONS.md", "docs/HANDOFF.md", "docs/HISTORY-WAIVER-CLEANUP.json", "docs/HISTORY-WAIVER-CLEANUP.md", "docs/OWNER-DECISION-DOSSIER.json", "docs/OWNER-DECISION-DOSSIER.md", "docs/POSTDELETE-EXECUTION-READINESS.json", "docs/PRIVACY-CI.md", "docs/patches/history-waiver-removal.patch", "scripts/secret_scan.py"], "shape": {"ok": true, "missing_removal_files": [], "unrelated_changed_files": [], "cascade_declared": ["docs/POSTDELETE-EXECUTION-READINESS.json", "docs/POSTDELETE-EXECUTION-READINESS.md", "docs/OWNER-DECISION-DOSSIER.json", "docs/OWNER-DECISION-DOSSIER.md"], "cascade_moved": ["docs/POSTDELETE-EXECUTION-READINESS.json", "docs/OWNER-DECISION-DOSSIER.json", "docs/OWNER-DECISION-DOSSIER.md"], "cascade_byte_identical": ["docs/POSTDELETE-EXECUTION-READINESS.md"], "cascade_missing_outputs": [], "cascade_moved_not_in_status": [], "cascade_unmoved_in_status": [], "cascade_before_sha256": {"docs/POSTDELETE-EXECUTION-READINESS.json": "b84f17cada98d18c635345e54488562dbb4d63a03b8e68b802e43167f6438e34", "docs/POSTDELETE-EXECUTION-READINESS.md": "e3bcb233edd8bca071464731b12a0140e7c5c5b00118a185193df8a196c012a3", "docs/OWNER-DECISION-DOSSIER.json": "bb07c7aacd456b187c08b0dab42d0aadaa5a5ced32fdced9a473feb25d2fcad7", "docs/OWNER-DECISION-DOSSIER.md": "375082b28a86a8a365bce9f267c20e39fc05edf0da6a541a362d783dc5490ecf"}, "cascade_after_sha256": {"docs/POSTDELETE-EXECUTION-READINESS.json": "84948008312db6b137bd43edee4d35bbf2d3e45a16074a66c26308a89e106348", "docs/POSTDELETE-EXECUTION-READINESS.md": "e3bcb233edd8bca071464731b12a0140e7c5c5b00118a185193df8a196c012a3", "docs/OWNER-DECISION-DOSSIER.json": "cad2b45e61b20f1c2a0f802af3d4baeb78c166c7f8fc7c3a541a43eeab45e148", "docs/OWNER-DECISION-DOSSIER.md": "b11244877f28974ce05fb3f05f51b18524afa57553807aae604d37610f3c57f6"}, "cascade_ok": true}, "said": "history-waiver-cleanup: waiver removed; D348 appended; post-delete cascade regenerated 4 declared output(s): 3 moved, 1 byte-identical. Next: steps 5 and 6 of docs/HISTORY-WAIVER-CLEANUP.md."}` | yes |
| docs/DECISIONS.md | the text before is a prefix of the text after; one entry appended, numbered next | `{"appended": ["D348"]}` | yes |
| scripts/secret_scan.py and the cleanup report | the table is empty; the report gains post_delete and keeps the evidence taken before | `{"table_empty": true, "post_delete": true, "evidence_kept": true}` | yes |
| the three files the patch covers | byte-identical to what docs/patches/history-waiver-removal.patch produces | `true` | yes |
| scripts/secret_scan.py --history | exit 0, no WAIVED line | `{"exit": 0, "waived_lines": 0}` | yes |
| history_waiver_cleanup.py verify --check | exit 0: the report is the record of the removal | `{"exit": 0}` | yes |
| post-delete cascade | the removal regenerated every artifact the cascade model declares; every declared output exists and is current, whether its bytes moved or were byte-identical | `{"exit": 0, "apply_removal_exit": 0, "files": ["docs/POSTDELETE-EXECUTION-READINESS.json", "docs/OWNER-DECISION-DOSSIER.json", "docs/OWNER-DECISION-DOSSIER.md"], "byte_identical": ["docs/POSTDELETE-EXECUTION-READINESS.md"], "declared": ["docs/POSTDELETE-EXECUTION-READINESS.json", "docs/POSTDELETE-EXECUTION-READINESS.md", "docs/OWNER-DECISION-DOSSIER.json", "docs/OWNER-DECISION-DOSSIER.md"], "missing_outputs": [], "status_mismatch": [], "said": "post-delete-cascade: every cascaded artifact is current"}` | yes |
| apply-removal a second time | exit 0, nothing written twice | `{"exit": 0}` | yes |
| make space-stats | exit 0 | `{"exit": 0, "also_changed": ["space/public/data/stats.json"]}` | yes |
| scripts/snapshot_freshness.py after make space-stats | exit 1, naming space/public/data/stats.json alone: the new decision entry changes the Space's statistics, which both dated snapshots hash (D125) | `{"exit": 1, "files_named": ["space/public/data/stats.json"]}` | yes |
| commit in the scratch clone (carried forward; not run here) | the tree is clean afterwards | `{"exit": 0, "clean": true}` | yes |
| make -k validate on the committed tree the removal leaves (carried forward; not run here) | the only targets that fail are the two snapshot gates and the test suite; the only test files with a failure are the three that hold the snapshots to the Space's statistics, and the fourth if and only if it failed before the removal (D211); no tracked file is written | `{"exit": 2, "pytest": ["4 failed, 3776 passed, 25 skipped"], "targets_failed": ["check-hf-publish", "check-release-metadata", "test"], "test_files_failed": ["tests/test_check_release_metadata.py", "tests/test_hf_publish.py", "tests/test_snapshot_freshness.py"], "also_changed": [], "baseline_test_files_failed": [], "expected_test_files": ["tests/test_check_release_metadata.py", "tests/test_hf_publish.py", "tests/test_snapshot_freshness.py"], "rule": "D211: the three required snapshot test files fail; a conditional one fails if and only if it failed before the removal", "log_sha256": "684da2e15e7d2925c8c8cbc60381764d77ac220b71fd600123981596180de1f2"}` | yes |

Every step row as expected: yes. For rows marked carried forward, 'as expected' is a fact about the embedded source rehearsal named below, not about this mechanics-only retake.

`make validate` was not part of this run.

The rows named `the conditional snapshot test files on the commit itself, before the removal`, `commit in the scratch clone`, `make -k validate on the committed tree the removal leaves` are carried byte-for-byte from the validation-bearing record this mechanics-only retake replaced. They were observed at 2026-12-06T08:59:03Z on commit `c498f335552b943fe97b364b6dc02b2142a90cbd` with removal-input digest `f372e2c1989180aebaa47ca7e5e496db81e06b3dd1299dc8cdc55f7a9ab0b9a1`; that source rehearsal's `all_ok` was yes. They are not validation of this rehearsal's commit `25f8e6519f7cc8f7f26306629bb53dc2812d1ce3`. Carrying them preserves the validation evidence the retake would otherwise make invisible; it does not make that evidence current, and it does not overwrite the completed negative rehearsal records under `docs/observations/waiver-rehearsal/`.

The rule the validate step was read by (`docs/DECISIONS.md` D211): `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` must fail; `tests/test_hf_dry_run.py` must fail if and only if it failed on the commit itself before the removal, which the carried source rehearsal's first step observed; no other test file may fail. `make validate` reads the record again by that rule.

The removal edit this rehearsed has SHA-256 `5c014406daf28ae085fff19ebe7460fa85dfdfe7152492598ef6cfdca2f917f7` (the text of `docs/patches/history-waiver-removal.patch`). `make validate` fails if the patch changes and this record does not.

What this found. The runbook used to end with `make validate` straight after `make space-stats`. That fails: the decision entry `make waiver-removal` appends changes `space/public/data/stats.json`, and `docs/AVAILABILITY.json` and `docs/HF-PUBLISH-PLAN.json` both hash that file (D125). The runbook in `docs/HISTORY-WAIVER-CLEANUP.md` now commits and pushes first, retakes the two snapshots, and validates after. The rehearsal cannot retake them, since that needs the network and a commit GitHub has, so what it holds is narrower: after the commit, those two gates and the tests that hold the same snapshots are all that fails, and the snapshot check names that file alone. A first rehearsal validated before committing and two more things failed, `check-deterministic` and two tests that read the list of tracked files, both because the removal deletes a tracked file; that is why step 5 commits first.

Limits. The scratch remote is a local repository, not GitHub: branch protection, the push itself, the snapshot retake and CI are not exercised. The decision entry the rehearsal wrote names the scratch remote and is discarded with it. The run is of one commit; a later commit that changes a gate, or adds a file that cites the waiver, is not covered until this is run again. `make validate` in the scratch clone reads the same installed dependencies as the checkout it was started from.

The entry number in the table is the next free one in `docs/DECISIONS.md` at the commit rehearsed. The removal numbers its entry when it runs, so an entry appended since then would move it; `make validate` fails when the number above is no longer the next free one, or when the commit rehearsed is not in `HEAD`'s history, until this is run again (D156).
