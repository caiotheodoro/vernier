# History waiver cleanup: evidence, owner runbook, removal patch

<!-- Rendered by scripts/history_waiver_cleanup.py from docs/HISTORY-WAIVER-CLEANUP.json. Do not edit: tests/test_history_waiver_cleanup.py fails if this file is not that rendering. -->

`scripts/secret_scan.py --history` reads every blob any ref reaches. One waiver lets it pass (`docs/DECISIONS.md` D109). This page is what a clone showed about the blob that waiver names, the steps that would let the waiver go, and the patch that removes it. The steps that delete are the owner's. Nothing in this repository runs them, and none had been run when this was written.

## State: branch not deleted, waiver in place

Evidence computed against commit `2eec0dde5234224f85d7d5c6379794fdabab4066` by `scripts/history_waiver_cleanup.py verify --remote`.

## Verdict

| Check | Holds |
|---|---|
| The blob id, SHA-256, rule, line and match digest in the waiver equal the ones recomputed from the blob | yes |
| The match is a header closed by the quote of its own literal; no key body, no key footer | yes |
| `HEAD` does not reach the blob | yes |
| Exactly one branch reaches the blob | yes |
| Every file that branch added is byte-identical somewhere in `HEAD`'s history | yes |
| Among the blobs only that branch reaches, the waived finding is the only finding | yes |
| Rehearsal in a scratch clone: bundle, delete, prune, strict scan, patch, restore | yes |

Lines the branch added to files it modified, and that `HEAD` does not have verbatim: 4. They are listed below, not judged.

## Blob `6369911b794d47a14b1fc47b3594b9a0767d5f87`

11851 bytes, 277 lines, SHA-256 `9377338bfcb54af7ef010d0b4b0d5f49fab0beae1658e0eafef08109efd7c933`. Findings by the scan's own rules: `private-key-block` at line 219 (match digest `03d104c669e3`). Key footer lines: 0. Lines that look like key body: 0.

Refs in the clone: 50. Reaching the blob:

- `hillclimb/w1/vernier-artifact-release` at `6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351`

### Is `hillclimb/w1/vernier-artifact-release` integrated?

Merge base with `HEAD`: `b08d4fa83c33b95534af2bfad3a230e0f064a9a3`. Commits `HEAD` does not have:

- `6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351` release: lock every membership manifest; keep the test's key marker out of the credential scan
- `3b50d5047b264ac683359734994cc1649c9ff1f7` release: deterministic public bundles, checksum index and frozen-input lock

| Path | Change | Blob at tip | Same bytes in `HEAD` history | First commit there | Same bytes at `HEAD` now |
|---|---|---|---|---|---|
| `.gitignore` | modified | `d1ae986271e7` | **no** |  | no |
| `Makefile` | modified | `9a0200310bfd` | **no** |  | no |
| `docs/RELEASE.md` | added | `fa5aa71412fa` | yes | `221d51d09521` | no |
| `release/FROZEN-INPUTS.sha256` | added | `dc00ec39108f` | yes | `221d51d09521` | yes |
| `scripts/build_release.py` | added | `e758355a5f35` | yes | `221d51d09521` | yes |
| `tests/test_build_release.py` | added | `4692b11107e3` | yes | `221d51d09521` | yes |

4 of 4 added files are in `HEAD`'s history byte for byte, first in `221d51d09521f38eadeac4ad2029c7fde1fd8d2d`. A file that changed at `HEAD` afterwards changed there, in commits `HEAD` has.

`.gitignore` was merged by hand: 2 of 2 lines the branch added are in the file at `HEAD` verbatim.

`Makefile` was merged by hand: 4 of 8 lines the branch added are in the file at `HEAD` verbatim. Absent:

```
cluster-posthoc inter-rater-v2 release release-verify check-frozen
release:       ## Build the deterministic public bundles + RELEASE_INDEX.json + SHA256SUMS under release/dist/. Uploads nothing (docs/RELEASE.md).
check-frozen:  ## Frozen inputs (pre-registrations, rubric, membership manifests, primary/retest labels, upstream prompts) still equal release/FROZEN-INPUTS.sha256.
validate: privacy-gate check-frozen test typecheck fixtures check-stale-prose check-prose-figures  ## All gates: structure, no placeholders, internal consistency, privacy, no stale design language.
```

### What deleting the branch removes

Objects no other ref and not `HEAD` reaches: 7 blobs, 2 commits, 9 trees. The blobs:

| Blob | Path | Bytes | Scan findings |
|---|---|---|---|
| `d1ae986271e7` | `.gitignore` | 3392 | none |
| `9a0200310bfd` | `Makefile` | 8317 | none |
| `dad0e5d45538` | `Makefile` | 8297 | none |
| `13c2e73773d7` | `docs/RELEASE.md` | 5014 | none |
| `1ee1e45dc6b3` | `release/FROZEN-INPUTS.sha256` | 1152 | none |
| `fa6c60bc39b4` | `scripts/build_release.py` | 19336 | none |
| `6369911b794d` | `tests/test_build_release.py` | 11851 | private-key-block |

### Rehearsal

Run in a throwaway clone made through git's transport, holding every ref of the clone above as a branch or tag. No ref of this repository or of the remote was changed.

| Step | Expected | Observed | OK |
|---|---|---|---|
| strict scan before deletion | exactly the waived finding | `[["private-key-block", "6369911b794d"]]` | yes |
| recovery bundle created and verified | git bundle verify exits 0 | `["6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351 refs/heads/hillclimb/w1/vernier-artifact-release"]` | yes |
| branch deleted, clone pruned | the waived blob is no longer in the clone | `false` | yes |
| objects only that branch reached | none survives the prune | `0` | yes |
| removal patch applies to HEAD | git apply exits 0 | `true` | yes |
| patched scripts/secret_scan.py --history (no waiver left, so a strict scan) | exit 0, no finding, no WAIVED line | `{"exit": 0, "waived_lines": 0}` | yes |
| branch restored from the bundle | same tip, same blob bytes | `{"hillclimb/w1/vernier-artifact-release": "6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351"}` | yes |
| patched scan once the branch is back | exit 1: with the waiver gone the scan refuses the blob again | `{"exit": 1}` | yes |

## The remote

`git ls-remote` on https://github.com/caiotheodoro/vernier at 2026-12-01T03:13:20Z: 48 refs (45 under `refs/heads`, 3 under `refs/tags`); listing SHA-256 `9e36098e7b5fd50d6ff2541a36b424cc63dc6e1b153b9ee49301d6886d132086`. Reaching a waived blob:

- `refs/heads/hillclimb/w1/vernier-artifact-release` at `6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351`

Remote refs whose tip the clone lacked, and so could not be checked: 1. Tracking refs that did not match the remote: 1.

- not checked: `refs/heads/hillclimb/w4/vernier-coverage-communication`

## Owner runbook

Order matters. If the waiver is removed while the branch exists, the `history` job in CI fails on every branch. If the branch is deleted and the waiver stays, nothing fails: the entry names one blob and is inert. So: delete first, remove second.

1. Refresh and re-verify. The preflight must end in GO and the tip must still be the one this page was computed for. The preflight reruns `make waiver-cleanup-check`, reads the remote and GitHub's API again, and writes nothing (`docs/HISTORY-WAIVER-OWNER-CHECK.md`).

   ```
   git fetch origin --prune
   make waiver-owner-preflight
   git rev-parse origin/hillclimb/w1/vernier-artifact-release   # expect 6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351
   ```

2. Keep a copy outside the repository. A bundle is a file, not a ref, so no scan reads it. Do not tag the tip: a tag is a ref. The last command fetches the bundle into a scratch repository that lacks the branch and checks the blob it gets back.

   ```
   git bundle create ../vernier-artifact-release-6fc2a3a.bundle origin/hillclimb/w1/vernier-artifact-release ^b08d4fa83c33b95534af2bfad3a230e0f064a9a3
   git bundle verify ../vernier-artifact-release-6fc2a3a.bundle
   sha256sum ../vernier-artifact-release-6fc2a3a.bundle
   python3 scripts/history_waiver_owner.py bundle ../vernier-artifact-release-6fc2a3a.bundle
   ```

3. Delete the branch. This is the only step that changes the remote, and the only one that is the owner's alone. `--force-with-lease` makes it fail if the branch moved since step 1.

   ```
   git push origin --delete --force-with-lease=refs/heads/hillclimb/w1/vernier-artifact-release:6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351 refs/heads/hillclimb/w1/vernier-artifact-release
   git fetch origin --prune
   ```

4. Remove the waiver. The command refuses unless no ref here or on the remote reaches the blob and the scan passes with no waiver. It empties `HISTORY_WAIVERS`, updates `docs/PRIVACY-CI.md` and `docs/HANDOFF.md`, appends a decision entry holding what it observed, records the observation in this page's JSON, and retakes the small generated-artifact cascade that observation invalidates (`scripts/post_delete_cascade.py`; today the owner-decision dossier). The second command writes nothing: it checks that the removal is whole and prints which steps are left.

   ```
   make waiver-removal
   make waiver-owner-postdelete
   ```

5. Rebuild the Space's statistics and commit on a branch CI runs on. Step 4 added a decision entry and the Space's statistics count them. Do not expect `make validate` to pass yet: `docs/AVAILABILITY.json` and `docs/HF-PUBLISH-PLAN.json` hash `space/public/data/stats.json`, so `check-release-metadata` and `check-hf-publish` fail until step 6 (D125; `docs/HISTORY-WAIVER-FOLLOWUP.md` has the rehearsal that showed it). The owner-decision dossier is not one of the allowed failures: step 4's cascade retake leaves it current before this commit.

   ```
   python3 scripts/secret_scan.py --history   # no WAIVED line, exit 0
   make space-stats
   git add -A && git commit -m 'secret-scan: remove the history waiver; its branch is deleted'
   git push
   ```

6. Retake the two dated snapshots on the pushed commit (network, read-only; `make space` needs node), commit the four files alone, then validate.

   ```
   make space
   make availability
   make hf-plan
   git add docs/AVAILABILITY.json docs/AVAILABILITY.md docs/HF-PUBLISH-PLAN.json docs/HF-PUBLISH-PLAN.md
   git commit -m 'snapshots: retaken after the waiver removal (D125)'
   make validate
   git push
   ```

Without `make`: `git apply docs/patches/history-waiver-removal.patch` makes the same three file edits as step 4, checks nothing, and writes no decision entry, observation or cascaded artifact. Use it only after step 3, write the entry by hand, run `python3 scripts/post_delete_cascade.py --write`, and delete the patch file in the same commit.

### Putting the branch back

```
git fetch ../vernier-artifact-release-6fc2a3a.bundle refs/remotes/origin/hillclimb/w1/vernier-artifact-release:refs/heads/hillclimb/w1/vernier-artifact-release
git push origin refs/heads/hillclimb/w1/vernier-artifact-release
```

Or, from any clone that still has the commit: `git push origin 6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351:refs/heads/hillclimb/w1/vernier-artifact-release`. Once it is back the scan refuses again; restore the `HISTORY_WAIVERS` entry from D109's commit with it.

## What this does not establish

- That the blob is gone from GitHub after the deletion. GitHub can serve an unreferenced commit by its id for some time, and a fork or another clone keeps its own copy. The blob holds no credential, so this is a statement about the scan passing, not about a leak being closed.
- That no pull-request ref holds it. `git ls-remote` lists `refs/pull/*` when they exist; the listing above is what it returned through the access this clone had.
- That the hand-merged lines listed as absent are unimportant. They are shown so the owner can read them.
- Anything about a clone other than the one this ran in. A stale clone keeps its tracking ref, and its scan keeps printing the waiver or, after the removal, refusing, until `git fetch --prune`.

`docs/HISTORY-WAIVER-FOLLOWUP.md` (`docs/DECISIONS.md` D138) takes the first three further: what GitHub's API says about forks and pull requests, the hand-merged Makefile judged rule by rule, and the steps after the deletion run to the end against a scratch remote.
