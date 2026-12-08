# vernier wave-26 integration report

Date: 2026-12-08 UTC  
Integration branch: `hillclimb/w26-integrated-vernier`  
Base: `b4f11d827b61c192adc3b5fddb030d969a6268ed` (`hillclimb/w25-integrated-vernier`)  
Final integration head: `408fc4f6f8317791549c630a36b35492d2ce1251`  
Remote state: pushed to `origin/hillclimb/w26-integrated-vernier` at the same SHA

## Bottom line

Nine of ten wave-26 worker checkpoints were accepted and integrated. One checkpoint,
`efe43fe4304685f6fad659795772cae80b18ca44` (`vernier-integration410-commandmanifest-closure`),
was rejected because its exact byte-pinned 377-test observation could not remain true after the
other accepted checkpoints changed seven of those pinned test files. The rejection is a
composability rejection, not an accusation that the lane's standalone work was false.

The integration is **not green**, **not close-ready**, and makes **no owner, waiver,
held-run, publication, or close decision**. It is a preservation-quality integration of
procedural, evidence-accounting, environment-boundary, and audit work. No scientific result,
paper, dataset, evaluation output, registered input, or frozen input was changed.

## Accepted checkpoints

| Checkpoint | Exact head | Accepted contribution |
|---|---:|---|
| wave25 exact hosted red-run harvest | `1052f509313fe4e14f4aeac50f3c15b59c1485ef` | Pins hosted run 48050750295 as red evidence and records the final wave-25 artifact outcome without laundering it into validation. |
| HEAVY_ALLOWED postdelete negative rehearsal | `7af26efdd7df623784acd81a8bc327419d075f63` | Completes a negative, no-deletion rehearsal at wave-25 head `b4f11d8` in a contract-compliant torch environment; explicitly not a final-content rehearsal. |
| runbook/held-run close-order conditional | `8a8f94a297a810669396ea7ded08f1ecc73ae32a` | Renews the wave-26 exact blocker: close remains stopped before post-delete rehearsal. |
| space publish-plan current-bytes retake | `6198a698c2f0e1710d16d5d53d1b4c3a9b76533b` | Repairs the Space publish-plan byte-pin/continuity mechanism for changing statistics without uploading anything. |
| ciobservations held-run refusal root-cause repair | `cde411463520dd45a8439a7206fab8fe32dbaff2` | Diagnoses the held-run refusal to its two roots, repairs the zero-byte duplicate collision, and reopens/affirms D141's comparison. |
| strict typecheck environment boundary | `2cc48ae3f09a1edb0a7fbc780c70f58a50d5b765` | Executes strict typechecking in a reusable Python 3.11 environment and pins the environmental boundary honestly. |
| heavyweight replay scope provenance hardening | `8d83b1a27176bb9580aaf055db27b4680d68ed7c` | Machine-pins heavyweight replay scope so offline-pass exclusions cannot be silently lost. |
| snapshot owner-packet dependency fixedpoint | `5735a4084372486d70ed7bdc1edd1de237f91bec` | Repairs the owner-packet dependency fixed point while deliberately leaving archive/rehearsal debt visible. |
| adversarial wave-25 verifier integration audit | `62089724f7cd818f20bd65795ce06086c9477ea6` | Adds a hostile audit of wave-25 verifier/integration evidence, including red-hosted posture, accretion, close-order dependency, and rejection evidence. |

## Rejected checkpoint

`efe43fe4304685f6fad659795772cae80b18ca44` — `vernier-integration410-commandmanifest-closure`.

Reason: after the other eight initially accepted lanes were merged, seven test files in its
377-command pinned manifest had changed. Its exact standalone observation therefore could not be
carried forward as a current exact-head fact. Because integration composition, not the lane's
local premise, invalidated the pin, it was rejected rather than merged and then falsified. No
part of that lane is an ancestor of the final integration branch.

## Decision-number reconciliation

Several worker branches reused `D324`. Final entries were renumbered consistently:

- `D324` — ciobservations root cause/repair
- `D325` — strict typecheck environment boundary
- `D326` — heavyweight replay scope provenance
- `D327` — owner-packet dependency fixedpoint
- `D328` — hostile wave-25 verifier integration audit
- `D329` — wave-26 integration composition decision

The decision ledger also records the exact nine accepted heads, the rejection of the 410 lane,
and the fact that close execution remains stopped.

## Integration commits added after worker merges

The final history contains 30 commits after base `b4f11d8`, including 9 merge commits. The
integration-specific repair/fixed-point commits are:

- `68e974c4c53d48b762bd735092f0167b366d78f6` — remove a conflict-marker residue accidentally introduced during diff3 conflict resolution.
- `2ccddf3b32ee63f0a1f97523fea37fdf5654d2cd` — reconcile wave-26 generated fixed points.
- `2bf6720e33db2b4d7f28437fc3eb8345ea1622eb` — account for wave-26 checkpoint composition.
- `5ffb2ff780ce7568473e1556089fa9c9b940a6ab9f68341ee` — retake the publish plan for wave-26 statistics.
- `4c235dbbbe50f057295f9c9b940a6ab9f68341ee` — cover publish-plan retake continuity.
- `3d384c88561d6fef8a1a87ea042738dec8cbe964` — rebind the owner dossier after publish-plan continuity.
- `408fc4f6f8317791549c630a36b35492d2ce1251` — make the wave-26 spread-rootcause test strictly typed.

A preservation push was made at `408fc4f` while focused validation was still running, on the
checkpoint-safety instruction. The validation subsequently completed; no evidence was stamped
over or rewritten. There are no later local commits and the pushed branch exactly matches local
HEAD.

## Diff surface and frozen-input compliance

Integration diff summary against `b4f11d8`:

- 121 files changed
- 11,641 insertions, 420 deletions
- 87 `docs/` files, 16 `scripts/` files, 15 `tests/` files, plus `Makefile`, `pyproject.toml`,
  and `space/public/data/stats.json`

No diff touches `src/`, `data/`, `results/`, `eval/`, `paper/`, or `README.md` as a scientific
surface. In particular, frozen inputs were not edited:

- `docs/PRE-REGISTRATION.md`
- `docs/PREREG-V2.md`
- `docs/RUBRIC.md`
- `data/membership/G200-*.json`
- frozen label/tool inputs

`git diff --check b4f11d8..HEAD` passed. `scripts/check_frozen_files.py` and the frozen-input
checks passed. `docs/private/` remains absent/ignored; the privacy gate and secret scan passed.

## Validation performed at/near final head

Environment: reusable Python 3.11 torch-capable environment at
`/home/ubuntu/repos/w26-shared-work/vernier-HEAVY_ALLOWED-postdelete-environment-torch-rehearsal/.venv/bin`,
with `PYTHONPATH` set to the integration checkout.

### Passing checks

- Full strict typecheck: **PASS**, 411 source files.
- Deterministic offline reproduction gate: **PASS** — 21 generators byte-identical and h6 replay
  bit-identical; heavyweight exclusions explicit.
- `check_wave25run_48050750295_harvest.py --check`: **PASS** — run 48050750295 is consistently
  red evidence, not validation.
- CI workflow static gate: **PASS**.
- Release hygiene: **PASS**.
- Heavyweight environment contract: **PASS**.
- DINOv2 spread root-cause fixed point: **PASS** after admitting its machine-flag/comparison
  booleans into the registered-boundary checker.
- CI-runs status consistency: **PASS** — the record predates this integration and the handoff says so.
- `check_ci_observations.py`: **PASS as a gate**, while intentionally reporting NOT CLOSED for
  the held run 46605091535; that is the rule preserving refusal evidence, not a green claim.
- Space build/publish-plan/continuity chain: **PASS** after retakes; nothing was uploaded.
- Owner dossier and DINOv2 owner-decision cascade: **PASS** and remain NOT DECIDED.
- Postdelete and held-run readiness fixed points: **PASS** as readiness/dependency records; they
  are not execution or validation-green evidence.
- Registered-boundary consistency after repair: **PASS** for the admitted boundary table and
  regenerated `docs/REGISTERED-BOUNDARIES.{json,md}`.
- Secret scan, release hygiene, stale prose, prose figures, privacy gate, workflow shape, and
  frozen-input/frozen-file checks: **PASS**.
- Archive object digest control: the byte-exact wave-25 artifact object hash equals its filename.

### Focused pytest result

Focused affected-surface pytest completed after the preservation push:

```text
23 failed, 551 passed in 263.11s (0:04:23)
```

This red result is retained as evidence, not hidden. The failures are concentrated in known
structural/procedural debt and stale rehearsal/fixed-point areas:

1. **Held-run owner packet, 10 failures** — the archive is two waves behind the wave-26
   integration while the packet permits at most one; the stored in-history rehearsal was taken
   on other reports/tolerance/gate inputs and remains deliberately stale. No rehearsal was run
   out of close order.
2. **Wave-23/wave-24/wave-25 adversarial audit interactions, 8 failures** — the registered
   boundary adoption retake is incomplete, so B3 remains visible; the wave-25 strict-red ledger
   facts have advanced beyond the verifier-era horizon; wave-25 report accretion is now present;
   close-audit open items include B3 in addition to stale held-run history.
3. **History waiver followup, 3 failures** — its stored rehearsal is stale with respect to the
   current removal-input digest and next free decision number (`D330` rather than stored `D262`).
   Retaking it belongs to close-order execution and was not done here.

The broad full test suite was not rerun from scratch because interrupted-wave evidence already
established the suite shape and the strongest missing evidence was the affected-surface run
above. This was deliberate: the user instruction prioritized narrow missing checks and a sound
integration over restarting broad suites.

## Intentionally open red ledger / debt

These items remain open and must not be read as validation or close readiness:

- **No green exact-head hosted validation exists.** This integration does not claim one.
- **Hosted validation for wave-25 final head `b4f11d8` is red**; run 48050750295 completed with
  validate/space failure and is now accounted for as red evidence.
- **Close execution remains stopped before post-delete rehearsal.** The completed wave-26
  negative rehearsal is not a retake of final integration content and does not authorize close.
- **Owner, waiver, held-run, and publication remain NOT DECIDED.**
- **Evidence archive is structurally open for wave 25.** `check-evidence-archive` refuses with
  one finding: the tree is wave-26 integration and wave-25 is not closed in `docs/archive/`.
  This is inherited structural debt, not a new concealed defect.
- **Held-run owner packet intentionally refuses** with two findings: archive lag and stale
  rehearsal inputs.
- **Strict red-history horizon is not retaken for `408fc4f`.** `check-ci-red-history --strict`
  refuses because 29 non-ledger commits follow the last observation. The exacthosted lane's
  remaining instruction concerned retaking before a *final close push*. Because close remains
  stopped and this integration push is not close execution, no ledger observation was added after
  the push. A hosted run of the integration head would also have to finish before any honest
  strict observation. This debt is explicit.
- **Registered-boundary adoption retake is incomplete.** A legitimate integration repair to
  `scripts/check_registered_boundaries.py` changed the gate digest. Attempting the downstream
  adoption package exposed the required cascade: fuzz first, then survivors, then adoption. The
  cascade was not completed in this integration; B3 remains red and visible in the adversarial
  audit rather than being edited away.
- **`docs/AVAILABILITY.json` is stale against moving Space statistics**; its retake belongs to
  the close-order snapshot phase.
- **h2/DINOv2 heavyweight replay remains outside the deterministic offline gate.**
- **No close-order rehearsals were advanced.** In particular no post-delete, waiver-followup, or
  held-run in-history retake was executed as part of integration.

## Scientific-honesty assessment

The accepted lanes are procedural/evidence lanes. They do not alter scientific measurements,
labels, data selection, model outputs, paper claims, or registered analyses. Their value is in
preventing evidence laundering: red hosted runs remain red, heavyweight exclusions are explicit,
strict-typecheck scope is environmental rather than silent, offline-pass scope is machine-pinned,
and close dependencies are machine-visible.

The integration itself made only small wiring/fixed-point repairs:

- admitted the spread-rootcause machine flags into the dated Boolean boundary table;
- regenerated registered-boundary artifacts;
- repaired strict typing in one new test;
- retook generated owner/publish/continuity/handoff artifacts after composition;
- removed a conflict-marker residue.

No gate was weakened. No number was invented. No frozen file was edited. No private material was
used. No PR was opened and no publication/upload was performed.

## Integration verdict

**Accepted: 9 checkpoints. Rejected: 1 checkpoint. Pushed: yes.**

The pushed branch is a coherent integration and preservation checkpoint, but it is explicitly
**needs-fix / not close-ready**. The next responsible work is not owner decision or publication;
it is close-order evaluation under the project's own stopping rules, beginning from the visible
red debt above.
