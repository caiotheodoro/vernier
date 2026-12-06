# History waiver: the owner's steps, checked by a program

<!-- Rendered by scripts/history_waiver_owner.py from docs/HISTORY-WAIVER-OWNER-CHECK.json. Do not edit: tests/test_history_waiver_owner.py fails if this file is not that rendering. -->

`docs/HISTORY-WAIVER-CLEANUP.md` has the runbook; `docs/HISTORY-WAIVER-FOLLOWUP.md` has the steps after the deletion run through `make validate`. This page holds two further records. No branch was deleted and no history was rewritten to produce either: the deletion is the owner's (step 3 of the runbook), and the one delete this page reports was of a branch of a scratch repository made for the purpose.

## 1. Preflight: is it safe to delete today

Not recorded. `make waiver-owner-preflight` prints it; `python3 scripts/history_waiver_owner.py preflight --record` stores it.

## 2. The runbook's command lines, pasted as printed

Run at 2026-12-06T10:23:33Z on commit `3e107a9ac51c0b92692a74701fcb961eab9001a1` (work tree clean: yes), Python 3.11.18, git 2.56.0, by `scripts/history_waiver_owner.py rehearse-runbook`. The command lines were read out of the rendered runbook and run one by one through `bash` in a scratch clone whose only remote was a scratch bare repository of 165 refs; git was restricted to the `file` transport. Reaching the blob there before step 3: `hillclimb/w1/vernier-artifact-release`.

| Step | Expected | Observed | OK |
|---|---|---|---|
| step 1 as printed | every line exits 0 and the last prints the tip the page expects | `{"exits": [0, 0, 0], "tip_as_expected": true, "said": "ing ref is stale (`git fetch origin --prune` was run)\n  --   GitHub's API: forks, pull requests, branch protection, compare (not required for a GO)  [\"not asked: the remote is not a GitHub repository\"]\n  note: HEAD is 1 commit(s) past the commit the post-delete path was rehearsed on; 2 file(s) differ, 0 of them code or gate configuration.\nhistory-waiver-owner: GO. Every check holds. This command deleted nothing; the next steps are the owner's:\n    git bundle create ../vernier-artifact-release-6fc2a3a.bundle origin/hillclimb/w1/vernier-artifact-release ^b08d4fa83c33b95534af2bfad3a230e0f064a9a3\n    git bundle verify ../vernier-artifact-release-6fc2a3a.bundle\n    sha256sum ../vernier-artifact-release-6fc2a3a.bundle\n    python3 scripts/history_waiver_owner.py bundle ../vernier-artifact-release-6fc2a3a.bundle\n    git push origin --delete --force-with-lease=refs/heads/hillclimb/w1/vernier-artifact-release:6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351 refs/heads/hillclimb/w1/vernier-artifact-release\n    git fetch origin --prune\n  then steps 4 to 6 of docs/HISTORY-WAIVER-CLEANUP.md.\nmake[1]: Leaving directory '/tmp/vernier-waiver-runbook-6crmcn95/work'\n\n6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351\n"}` | yes |
| step 2 as printed | every line exits 0; one bundle file beside the clone, holding the tip under the name the way back fetches | `{"exits": [0, 0, 0, 0], "bundle": ["vernier-artifact-release-6fc2a3a.bundle"], "heads": ["6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351", "refs/remotes/origin/hillclimb/w1/vernier-artifact-release"]}` | yes |
| step 4 pasted before step 3 | refused: a non-zero exit and no file changed | `{"exits": [2, 2], "changed": []}` | yes |
| step 3's delete, pasted after the branch moved on the scratch remote | refused by the lease: a non-zero exit and the branch still there | `{"exit": 1, "branch_still_on_the_scratch_remote": true, "said_stale": true}` | yes |
| step 3 as printed | every line exits 0; no ref of the scratch remote or of the scratch clone reaches the blob | `{"exits": [0, 0], "scratch_remote": [], "scratch_clone": []}` | yes |
| step 4 as printed | every line exits 0; exactly the seven removal files plus the cascaded owner-dossier files change; the postdelete check, which the step runs, passes on the tree it leaves | `{"exits": [0, 0], "changed": ["docs/DECISIONS.md", "docs/HANDOFF.md", "docs/HISTORY-WAIVER-CLEANUP.json", "docs/HISTORY-WAIVER-CLEANUP.md", "docs/OWNER-DECISION-DOSSIER.json", "docs/OWNER-DECISION-DOSSIER.md", "docs/PRIVACY-CI.md", "docs/patches/history-waiver-removal.patch", "scripts/secret_scan.py"], "table_empty": true}` | yes |
| postdelete, called on the tree step 4 leaves | the removal is whole; steps 5 and 6 are listed as still to do | `{"removal_whole": true, "checks_failed": [], "steps_left": 2}` | yes |
| step 5 as printed | every line exits 0; the scan prints no WAIVED line; the work tree is clean and the scratch remote has the commit | `{"exits": [0, 0, 0, 0], "waived_lines": 0, "clean": true, "pushed": true}` | yes |
| postdelete, called after step 5 | the removal is whole; only step 6 is left, because the dated snapshots no longer describe the tree | `{"removal_whole": true, "snapshots_stale": true, "steps_left": 1}` | yes |
| "Putting the branch back" as printed, from the bundle step 2 wrote | every line exits 0; the scratch remote has the branch at the same tip and the blob with the pinned SHA-256 | `{"exits": [0, 0], "same_tip": true, "blob_as_pinned": true}` | yes |
| the scan once the branch is back and the table is empty | exit 1: it refuses the blob again | `{"exit": 1}` | yes |
| the scan with the table restored from the commit before the removal | exit 0, the waived finding printed as WAIVED | `{"exit": 0, "waived": true}` | yes |

Every step as expected: yes.

The lines that were run:

- step 1:

  ```
  git fetch origin --prune
  make waiver-owner-preflight
  git rev-parse origin/hillclimb/w1/vernier-artifact-release   # expect 6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351
  ```
- step 2:

  ```
  git bundle create ../vernier-artifact-release-6fc2a3a.bundle origin/hillclimb/w1/vernier-artifact-release ^b08d4fa83c33b95534af2bfad3a230e0f064a9a3
  git bundle verify ../vernier-artifact-release-6fc2a3a.bundle
  sha256sum ../vernier-artifact-release-6fc2a3a.bundle
  python3 scripts/history_waiver_owner.py bundle ../vernier-artifact-release-6fc2a3a.bundle
  ```
- step 3:

  ```
  git push origin --delete --force-with-lease=refs/heads/hillclimb/w1/vernier-artifact-release:6fc2a3ae0a2e11dd5d592d31b71d825fbaa20351 refs/heads/hillclimb/w1/vernier-artifact-release
  git fetch origin --prune
  ```
- step 4:

  ```
  make waiver-removal
  make waiver-owner-postdelete
  ```
- step 5:

  ```
  python3 scripts/secret_scan.py --history   # no WAIVED line, exit 0
  make space-stats
  git add -A && git commit -m 'secret-scan: remove the history waiver; its branch is deleted'
  git push
  ```
- the way back:

  ```
  git fetch ../vernier-artifact-release-6fc2a3a.bundle refs/remotes/origin/hillclimb/w1/vernier-artifact-release:refs/heads/hillclimb/w1/vernier-artifact-release
  git push origin refs/heads/hillclimb/w1/vernier-artifact-release
  ```

Digest of the runbook's command lines, step 6's included: `1239221336cbd0765c2e77ae780f0393db8c7baff4c3c8b6d39c9784825a1054`; of the removal edit: `f372e2c1989180aebaa47ca7e5e496db81e06b3dd1299dc8cdc55f7a9ab0b9a1`. `make validate` fails if the runbook prints other lines, or the removal edit changes, and this record does not.

Limits. A scratch bare repository is not GitHub: it has no branch protection, no pull-request refs and no credentials, so what step 3 was shown to do is delete under a lease and refuse when the lease is stale, in git itself. Step 6 was not run. `make validate` was not run here; section 3 of `docs/HISTORY-WAIVER-FOLLOWUP.md` is the run that includes it. The last two rows put the table back by checking the file out of the previous commit, which is one way to do what the runbook asks; the decision entry a real reversal needs was not written. The run is of one commit.
