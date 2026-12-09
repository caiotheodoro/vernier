# Circular validation/rehearsal blocker: what breaks it

<!-- Rendered by scripts/circular_validation_rehearsal_breaker.py from breaker.json. Do not edit. -->

Procedural analysis only. It runs no rehearsal, validation or test, edits no pin, record or allowlist, and chooses no owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv, close question. Live state is not stored here: `python3 scripts/circular_validation_rehearsal_breaker.py --status` replans from the checkout.

## The circle under the strict rules

Reaches the goal with no deviation and no owner input: **false**. One cycle found by search; each line is *state <- the action that makes it*, and that action needs the state on the next line (the last needs the first):

- `post-delete-record-validation-bearing <- post-delete-rehearsal`
- `strict-admission <- close-order-admission`
- `green-exact-head-log <- exact-head-validation`
- `held-rehearsal-inputs-current <- held-run-rehearsal-in-close-order`

Usable actions at the stop, and what each lacks:

- `waiver-count-control-follows-the-ruling` lacks `d347-ruled-by-the-owner`
- `retain-pins-reset-in-the-open` lacks `held-rehearsal-inputs-current`
- `exact-head-validation` lacks `held-rehearsal-inputs-current`, `retain-pins-equal-the-record`, `waiver-count-control-equals-the-allowlist`
- `close-order-admission` lacks `green-exact-head-log`
- `post-delete-rehearsal` lacks `held-rehearsal-inputs-current`, `retain-pins-equal-the-record`, `strict-admission`, `waiver-count-control-equals-the-allowlist`
- `runbook-rehearsal` lacks `post-delete-record-validation-bearing`
- `waiver-owner-package` lacks `post-delete-record-validation-bearing`, `runbook-record-current`
- `held-run-rehearsal-in-close-order` lacks `post-delete-record-validation-bearing`, `runbook-record-current`, `waiver-owner-package-current`
- `final-exact-head-validation` lacks `held-rehearsal-inputs-current`, `held-run-rehearsed-in-close-order`, `post-delete-record-validation-bearing`, `retain-pins-equal-the-record`, `runbook-record-current`, `waiver-count-control-equals-the-allowlist`, `waiver-owner-package-current`

## Smallest lawful breaks

A machine-only path exists: **false**. Owner inputs present in every smallest break: `owner-rules-on-d347`.

Break 1: `owner-rules-on-d347` + `held-run-worker-scope-freshness-retake`. Order of actions:

1. **owner-rules-on-d347** (owner) — owner input: accept the D347 allowlist entry, or reverse it and say what becomes of the archived object it covers
   - D347 is the integration's reading and says the owner may reverse it; with the entry the count control is red by design, without it secret-scan refuses the archived bytes, so neither side is green without the ruling
2. **waiver-count-control-follows-the-ruling** (methodology-record) — a decision entry citing the ruling, then the count control (or the allowlist and the archive object) brought to what was ruled
   - tests/test_w20_integration_audit.py pins the count; moving it, or the allowlist, without the ruling is the expectation-moving the control exists to refuse
3. **held-run-worker-scope-freshness-retake** (disclosed-deviation) — the two-commit procedure of docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md run while its preflight says NO-GO, with a decision entry stating the close-order deviation
   - D342 precedent: the rehearsal's fingerprinted inputs are gate programs and held/admitted report bytes, not the waiver artifacts; it is a freshness repair, completes no close-chain phase and is never reported as a close-order rehearsal
4. **retain-pins-reset-in-the-open** (methodology-record) — a decision entry naming the old and new recorded observation, then the pins of tests/test_held_run_report_wording.py and tests/test_w23_verifier_integration_audit.py set to the committed rehearsal
   - the pinning test's own docstring: a retaken rehearsal fails there until the pins are reset in the open with it; the reset follows the retake it describes, never precedes it, changes what the owner packet shows and so is reviewed; it is asked again after every retake and is no edit when the retake records what the pins hold
5. **generated-followers-retaken** (machine) — each stale generator's own write command, in dependency order, committed
   - a follower is retaken by its generator, never edited
6. **exact-head-validation** (machine) — make validate-log
   - the log is green only if every gate is; it is written under scratch/ (ignored) or outside the checkout and is never committed before admission, because a commit moves HEAD past the head the log names
7. **close-order-admission** (machine) — python3 scripts/closeorder_rehearsal_precondition_cascade.py --admit --validation-log <log>
   - the strict red-stop rule: red, absent, dirty, wrong-head, wrong-command or wrong-Python evidence is NO-GO
8. **post-delete-rehearsal** (machine) — make waiver-followup-rehearse
   - admission first; D211's equality then holds only if the tree the removal leaves fails the snapshot gates and files and nothing else, so every failure of the commit itself is carried into the rehearsal and refuses it
9. **runbook-rehearsal** (machine) — make waiver-runbook-rehearse
   - scripts/close_chain.py ORDER: after the post-delete record
10. **waiver-owner-package** (machine) — make waiver-owner-d149-d211 && make check-waiver-owner-d149-d211
   - scripts/close_chain.py ORDER: after both records
11. **held-run-rehearsal-in-close-order** (machine) — python3 scripts/ci_held_owner_packet.py --rehearse-in-history
   - the preflight of docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md is GO only when the three upstream records stand; two commits
12. **retain-pins-reset-in-the-open** (methodology-record) — a decision entry naming the old and new recorded observation, then the pins of tests/test_held_run_report_wording.py and tests/test_w23_verifier_integration_audit.py set to the committed rehearsal
   - the pinning test's own docstring: a retaken rehearsal fails there until the pins are reset in the open with it; the reset follows the retake it describes, never precedes it, changes what the owner packet shows and so is reviewed; it is asked again after every retake and is no edit when the retake records what the pins hold
13. **generated-followers-retaken** (machine) — each stale generator's own write command, in dependency order, committed
   - a follower is retaken by its generator, never edited
14. **final-exact-head-validation** (machine) — make validate-log
   - the admission log is of the head before the rehearsal commits; only a log of the head they leave says that head is green

Before any owner input, the non-owner inputs (`held-run-worker-scope-freshness-retake`) allow only this much, in this order, and no validation after it is green:

1. `held-run-worker-scope-freshness-retake`
2. `retain-pins-reset-in-the-open`
3. `generated-followers-retaken`

Each relaxable input taken alone:

- `owner-rules-on-d347` alone reaches the goal: **false**; stops with `retain-pins-reset-in-the-open` lacking `held-rehearsal-inputs-current`; `exact-head-validation` lacking `held-rehearsal-inputs-current`, `retain-pins-equal-the-record`; `close-order-admission` lacking `green-exact-head-log`; `post-delete-rehearsal` lacking `held-rehearsal-inputs-current`, `retain-pins-equal-the-record`, `strict-admission`; `runbook-rehearsal` lacking `post-delete-record-validation-bearing`; `waiver-owner-package` lacking `post-delete-record-validation-bearing`, `runbook-record-current`; `held-run-rehearsal-in-close-order` lacking `post-delete-record-validation-bearing`, `runbook-record-current`, `waiver-owner-package-current`; `final-exact-head-validation` lacking `held-rehearsal-inputs-current`, `held-run-rehearsed-in-close-order`, `post-delete-record-validation-bearing`, `retain-pins-equal-the-record`, `runbook-record-current`, `waiver-owner-package-current`
- `held-run-worker-scope-freshness-retake` alone reaches the goal: **false**; stops with `waiver-count-control-follows-the-ruling` lacking `d347-ruled-by-the-owner`; `exact-head-validation` lacking `waiver-count-control-equals-the-allowlist`; `close-order-admission` lacking `green-exact-head-log`; `post-delete-rehearsal` lacking `strict-admission`, `waiver-count-control-equals-the-allowlist`; `runbook-rehearsal` lacking `post-delete-record-validation-bearing`; `waiver-owner-package` lacking `post-delete-record-validation-bearing`, `runbook-record-current`; `held-run-rehearsal-in-close-order` lacking `post-delete-record-validation-bearing`, `runbook-record-current`, `waiver-owner-package-current`; `final-exact-head-validation` lacking `held-run-rehearsed-in-close-order`, `post-delete-record-validation-bearing`, `runbook-record-current`, `waiver-count-control-equals-the-allowlist`, `waiver-owner-package-current`

## Cuts that are refused

- `admit-on-red-or-absent-log`: weakens the strict red-stop rule. Refused by `scripts/closeorder_rehearsal_precondition_cascade.py validation_log_blockers / live_admission`.
- `admit-on-a-log-of-another-head`: a green log of an ancestor says nothing of the commits after it. Refused by `scripts/closeorder_rehearsal_precondition_cascade.py validation_log_blockers`.
- `widen-the-d211-equality`: tolerating a non-snapshot failure on the removal tree is the owner's undecided waiver rule, and hides red. Refused by `scripts/history_waiver_followup.py expected_test_files`.
- `move-the-waiver-count-pin-without-a-ruling`: moves an expectation to hide a waiver added during integration. Refused by `tests/test_w20_integration_audit.py`.
- `move-the-retain-pins-silently`: changes what the owner packet shows under `retain` with no record. Refused by `tests/test_held_run_report_wording.py`.
- `mechanics-only-post-delete-as-validation-bearing`: a narrowed or mechanics-only run cannot see a further failing gate. Refused by `scripts/history_waiver_owner.py post_delete_rehearsal_problems`.
- `report-the-freshness-retake-as-close-order`: D342: the deviation completes no close-chain phase. Refused by `scripts/heldrun_rehearsal_execution_readiness.py preflight`.

## Where the admission log may be

The admission log names HEAD and the admission refuses a dirty tree, so the log is ignored by git or outside the checkout, and is archived only after the cascade it admits has been admitted. Ask with `python3 scripts/circular_validation_rehearsal_breaker.py --log-placement FILE`.

## Limits

The model is this lane's reading of the rules each action cites; a rule read wrongly here is a defect of the model, not a change of the rule. A reachable goal is a plan, not evidence that any step holds when run. No docs/DECISIONS.md entry is added in this worker lane: the append would move the post-delete rehearsal's next-free-entry input. Each deviation and methodology action above carries its own entry when it is taken.
