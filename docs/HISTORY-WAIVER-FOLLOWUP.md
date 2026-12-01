# History waiver: what the cleanup report left open, observed

<!-- Rendered by scripts/history_waiver_followup.py from docs/HISTORY-WAIVER-FOLLOWUP.json. Do not edit: tests/test_history_waiver_followup.py fails if this file is not that rendering. -->

`docs/HISTORY-WAIVER-CLEANUP.md` ends with what it does not establish. This page takes three of those items: the hand-merged lines it listed and did not judge, what GitHub says beyond a ref listing, and what `make validate` says about the tree that `make waiver-removal` leaves. No branch was deleted and no history was rewritten to produce it; the deletion is still the owner's (`docs/HISTORY-WAIVER-CLEANUP.md`, step 3).

## 1. The hand-merged Makefile, judged by rule

Computed against commit `e2ad2bdb0324c6302e3da5dfd64195595ece38fd`. The cleanup report compares lines; a line that was reworded at `HEAD` counts there as absent. This compares rules: a target the branch defined must be defined at `HEAD`, and a prerequisite the branch gave a target must still be one of that target's.

`Makefile` on `hillclimb/w1/vernier-artifact-release` (`6fc2a3ae0a2e`):

| | Count | Missing at `HEAD` |
|---|---|---|
| Targets the branch defined: `check-frozen`, `release`, `release-verify` | 3 | none |
| Prerequisites the branch added: `.PHONY: check-frozen`, `.PHONY: release`, `.PHONY: release-verify`, `validate: check-frozen` | 4 | none |

Every rule the branch added to a hand-merged Makefile is at `HEAD`: yes.

Limit: rules only. Help text after `##` and comments are not compared, and a recipe is compared by the cleanup report's line check, not here.

## 2. GitHub, beyond the ref listing

Not read. `make waiver-followup-github` reads it (network, read-only).

## 3. The whole post-delete path, rehearsed

Not run. `make waiver-followup-rehearse` runs it (several minutes; offline).
