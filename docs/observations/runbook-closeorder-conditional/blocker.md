# Runbook/close-order conditional lane: exact blocker

<!-- Rendered by scripts/runbook_closeorder_conditional.py from blocker.json. Do not edit. -->

Evaluated content: `408fc4f6f8317791549c630a36b35492d2ce1251` (the wave-26 integrated head this worker branch was cut from).

**Conditional gate:** Execute the runbook rehearsal, then the waiver-owner package cascade and the held-run in-history rehearsal/owner-packet cascade in their encoded close order if and only if the post-delete rehearsal holds at correct current content; otherwise renew the exact blocker.

**Gate result:** the post-delete rehearsal does **not** hold at correct content: the removal edit changed since it was rehearsed; removal rehearsal: it appended D262, and the next free entry in docs/DECISIONS.md is now D330; run `make waiver-followup-rehearse`.

The machine-checkable comparisons are:

- rehearsed removal-input digest `f372e2c1989180aebaa47ca7e5e496db81e06b3dd1299dc8cdc55f7a9ab0b9a1`;
- removal-input digest at the evaluated content `93b818efcfa4ec1f50ae94037e3dba5ea4bce975743b5153276826004aebbf67`;
- entry/entries the rehearsal appended: `D262`;
- next free decision entry at the evaluated content: `D330`.

Because the gate is false, this lane executed none of the following: post-delete rehearsal, runbook rehearsal, waiver-owner package cascade, held-run in-history rehearsal, or held-run owner-packet cascade. It wrote no owner decision and changed no owner, waiver, held-run, publication, deposit, tag, pull-request, arXiv or close state; each remains NOT DECIDED by this lane.

No `docs/DECISIONS.md` entry is added in this worker lane: writing D330 here would itself move the next-free-entry blocker and further invalidate the rehearsal being evaluated. This generated artifact is the lane checkpoint; any ordinary integration decision entry belongs to later final content.

## Encoded recovery order

The owner-order rule returns `make waiver-followup-rehearse`, then `make waiver-runbook-rehearse` because the runbook record exists and holds no failed step, which is all the suite asks of it on the tree the removal leaves. After a current post-delete rehearsal, the encoded close order puts the waiver-owner package before the held-run in-history rehearsal; the full cascade is:

1. `make waiver-runbook-rehearse`
2. `make waiver-owner-check`
3. commit exactly docs/HISTORY-WAIVER-OWNER-CHECK.json and docs/HISTORY-WAIVER-OWNER-CHECK.md
4. `make waiver-owner-d149-d211`
5. `make check-waiver-owner-d149-d211`
6. commit exactly docs/WAIVER-OWNER-D149-D211.json and docs/WAIVER-OWNER-D149-D211.md
7. `python3 scripts/postdelete_execution_readiness.py --check`
8. `python3 scripts/heldrun_rehearsal_execution_readiness.py --check`
9. execute the exact two-commit held-run in-history rehearsal procedure in docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md
10. `python3 scripts/close_chain.py status`

The held-run step is close-chain phase `held-run-history-rehearsal` at position 8, requires `post-delete-rehearsal`, `runbook-rehearsal`, `waiver-owner-package`, and is executed only through `docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.md`. Its heavyweight nested command is `python3 scripts/ci_held_owner_packet.py --rehearse-in-history`; this artifact does not run it.

## Limits

This is procedural blocker evidence only. It is not a rehearsal, a validation result, a close record, or a green claim. The first recovery command is the heavyweight post-delete rehearsal; this artifact does not authorize it or the later multi-clone held-run rehearsal in a worker-only lane. They belong to integration scope at then-current repaired content. The stale successful rehearsal is evidence only of the commit it names; preserved failed rehearsals remain negative evidence and are not rewritten. No frozen input, label, membership manifest, registered record or scientific result artifact is an input to or output of this lane.
