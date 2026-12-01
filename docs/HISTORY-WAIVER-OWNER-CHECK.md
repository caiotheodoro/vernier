# History waiver: the owner's steps, checked by a program

<!-- Rendered by scripts/history_waiver_owner.py from docs/HISTORY-WAIVER-OWNER-CHECK.json. Do not edit: tests/test_history_waiver_owner.py fails if this file is not that rendering. -->

`docs/HISTORY-WAIVER-CLEANUP.md` has the runbook; `docs/HISTORY-WAIVER-FOLLOWUP.md` has the steps after the deletion run through `make validate`. This page holds two further records. No branch was deleted and no history was rewritten to produce either: the deletion is the owner's (step 3 of the runbook), and the one delete this page reports was of a branch of a scratch repository made for the purpose.

## 1. Preflight: is it safe to delete today

Not recorded. `make waiver-owner-preflight` prints it; `python3 scripts/history_waiver_owner.py preflight --record` stores it.

## 2. The runbook's command lines, pasted as printed

Not run. `make waiver-runbook-rehearse` runs it (offline; several minutes).
