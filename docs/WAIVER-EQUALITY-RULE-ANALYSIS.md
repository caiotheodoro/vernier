# D149's equality rule and the fourth file that passed: an analysis

<!-- Rendered by scripts/waiver_equality_rule_analysis.py from docs/WAIVER-EQUALITY-RULE-ANALYSIS.json. Do not edit: tests/test_waiver_equality_rule_analysis.py fails if this file is not that rendering. -->

**This page decides nothing and changes no rule.** Where it was written, the post-delete rehearsal (`make waiver-followup-rehearse`) held when the test files that fail on the tree the waiver's removal leaves are exactly the four of `SNAPSHOT_TESTS` in `scripts/history_waiver_followup.py` (D149). In this checkout that script carries the rule D211 wrote, which the table below calls `equality-with-baseline`, merged beside this analysis by the fourteenth integration (D221); the readings below are unchanged by that, and where they say "the rule" of the rehearsal without a name they mean D149's. The fourth is `tests/test_hf_dry_run.py`. This page asks what makes that file fail, puts every full rehearsal on file under D149's rule and under each corrected rule that could be stated, and says what adopting each would change. `docs/WAIVER-RULE-DECISION.md` is the earlier package on the unmerged counterfactual rule; this page does not replace it.

## What is on file

- Full rehearsals on file: 12; run with four names: 9, of which the fourth file failed in 7 and passed in 2.
- Probes: 10 (7 of a commit as it is, 3 of a constructed tree). Rehearsals whose commit has a probe: 6.
- A probe runs the four named files, in a scratch remote and clone, on a commit as committed and on the tree the removal leaves. It is not a rehearsal.

## What makes the fourth file fail: the probes

| probe | tree | fourth file since `3f5878d` | failing files, as committed | failing files, after the removal | fourth file's failing tests, as committed | after the removal | derived half differs, as committed | after the removal |
|---|---|---|---|---|---|---|---|---|
| `w13-rehearsed-8169b5e` | `8169b5e` | yes | `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | none | none | none | none |
| `head-0cff556` | `0cff556` | yes | none | `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | none | none | none | none |
| `w12-rehearsed-6124d48` | `6124d48` | yes | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `test_the_committed_plans_derived_half_is_what_this_checkout_derives` | `test_the_committed_plans_derived_half_is_what_this_checkout_derives` | `targets.dataset.staged` | `targets.dataset.staged` |
| `w11-rehearsed-824d2fb` | `824d2fb` | no | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `package_lock_sha256` is 0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.dataset.staged_configs` is not what this checkout derives]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.model.check_errors` is not what this checkout derives]`; `test_the_committed_plans_derived_half_is_what_this_checkout_derives` | `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `package_lock_sha256` is 0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.dataset.staged_configs` is not what this checkout derives]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.model.check_errors` is not what this checkout derives]`; `test_the_committed_plans_derived_half_is_what_this_checkout_derives` | `targets.dataset.staged` | `targets.dataset.staged` |
| `w10-full-run-2a376e0` | `2a376e0` | no | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `package_lock_sha256` is 0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.dataset.staged_configs` is not what this checkout derives]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.model.check_errors` is not what this checkout derives]` | `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `package_lock_sha256` is 0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.dataset.staged_configs` is not what this checkout derives]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.model.check_errors` is not what this checkout derives]` | none | none |
| `d149-first-four-af09baa` | `af09baa` | no | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `package_lock_sha256` is 0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.dataset.staged_configs` is not what this checkout derives]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.model.check_errors` is not what this checkout derives]` | `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `package_lock_sha256` is 0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.dataset.staged_configs` is not what this checkout derives]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.model.check_errors` is not what this checkout derives]` | none | none |
| `w13-rehearsed-34be031` | `34be031` | yes | `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | none | none | none | none |
| `head-with-plan-of-6124d48` | `0cff556` with `docs/HF-PUBLISH-PLAN.json` of `6124d48` with `docs/HF-PUBLISH-PLAN.md` of `6124d48` | yes | `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `test_the_committed_plans_derived_half_is_what_this_checkout_derives` | `test_the_committed_plans_derived_half_is_what_this_checkout_derives` | `targets.dataset.staged` | `targets.dataset.staged` |
| `head-with-test-file-before-3f5878d` | `0cff556` with `tests/test_hf_dry_run.py` of `54368c1` | no | none | `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | none | `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `package_lock_sha256` is 0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `repo_card_digest` is sha256:0; this checkout gives ]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.dataset.staged_configs` is not what this checkout derives]`; `test_a_plan_whose_derived_values_this_checkout_does_not_produce_is_refused[<lambda>-plan `targets.model.check_errors` is not what this checkout derives]` | none | none |
| `head-with-plan-of-617f0d5` | `0cff556` with `docs/HF-PUBLISH-PLAN.json` of `617f0d5` with `docs/HF-PUBLISH-PLAN.md` of `617f0d5` | yes | `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | `tests/test_check_release_metadata.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py` | none | none | none | none |

Read from those rows. Each statement is computed; one that does not stand is printed as not standing.

1. On every probed commit that has the fourth file as it is since `3f5878d`, the tests of that file that fail on the tree the removal leaves are the tests that fail on the commit before the removal: the removal makes no test of the fourth file fail.  
   *Stands:* **yes**. *Read from:* `w13-rehearsed-8169b5e`, `head-0cff556`, `w12-rehearsed-6124d48`, `w13-rehearsed-34be031`.
2. On every probed commit the removal leaves the plan's derived half as it found it: what differs from the checkout before differs after, and nothing else.  
   *Stands:* **yes**. *Read from:* `w13-rehearsed-8169b5e`, `head-0cff556`, `w12-rehearsed-6124d48`, `w11-rehearsed-824d2fb`, `w10-full-run-2a376e0`, `d149-first-four-af09baa`, `w13-rehearsed-34be031`.
3. On every probed commit that has the fourth file as it was before `3f5878d`, the file's failure cases (its parametrised test) fail on the tree the removal leaves: D149's sentence described the file as it then was.  
   *Stands:* **yes**. *Read from:* `w11-rehearsed-824d2fb`, `w10-full-run-2a376e0`, `d149-first-four-af09baa`.
4. On every one of those commits the failure cases already failed on the commit, before the removal (a rehearsal runs mid-close, on a commit whose snapshots are already behind): before `3f5878d` too, a fourth failure in a rehearsal's record did not show that the removal made it.  
   *Stands:* **yes**. *Read from:* `w11-rehearsed-824d2fb`, `w10-full-run-2a376e0`, `d149-first-four-af09baa`.
5. Constructed: the integrated head with only the fourth file put back as it was before `3f5878d`. The file passes on that tree and after the removal fails in its failure cases and in nothing else, with the plan's derived half still the checkout's: that commit's change to the failure cases, which took the committed snapshots as a passing baseline, is what stopped the removal from failing the file.  
   *Stands:* **yes**. *Read from:* `head-with-test-file-before-3f5878d`.
6. On the commit the twelfth close rehearsed, the fourth file already failed before any removal, and the plan's derived half was not the checkout's: the fourth failure that rehearsal recorded was a retake that was due, not the removal's.  
   *Stands:* **yes**. *Read from:* `w12-rehearsed-6124d48`.
7. Constructed: the integrated head with the publish plan of the commit the twelfth close rehearsed. The fourth file fails before the removal and after it, in the same tests: a plan behind the tree is enough for four files to fail, with or without a removal.  
   *Stands:* **yes**. *Read from:* `head-with-plan-of-6124d48`.
8. On the commits the thirteenth integration rehearsed, on its head, and on its head with the twelfth close's final plan, the fourth file passes before the removal and after it, and the plan's derived half is the checkout's in both states: on this tree no rehearsal can end with four files failing.  
   *Stands:* **yes**. *Read from:* `w13-rehearsed-8169b5e`, `head-0cff556`, `w13-rehearsed-34be031`, `head-with-plan-of-617f0d5`.
9. On at least one probed commit the three other named files already fail before the removal, in the tests that fail after it: on such a commit the list of files that fail does not show that the removal is what made them fail.  
   *Stands:* **yes**. *Read from:* `w13-rehearsed-8169b5e`, `w12-rehearsed-6124d48`, `w11-rehearsed-824d2fb`, `w10-full-run-2a376e0`, `d149-first-four-af09baa`, `w13-rehearsed-34be031`.
10. On every probed commit on which none of the four files fails before the removal, exactly the three fail after it.  
   *Stands:* **yes**. *Read from:* `head-0cff556`.
11. On every probed commit the three other named files fail on the tree the removal leaves.  
   *Stands:* **yes**. *Read from:* `w13-rehearsed-8169b5e`, `head-0cff556`, `w12-rehearsed-6124d48`, `w11-rehearsed-824d2fb`, `w10-full-run-2a376e0`, `d149-first-four-af09baa`, `w13-rehearsed-34be031`.

## The rules

| rule | status | what it says | what it needs beyond today's record |
|---|---|---|---|
| `equality-four` | D149; the rule the checkout carried where this analysis was written, and that `scripts/history_waiver_followup.py` no longer carries since D211 was merged beside it (D221) | the files that fail are exactly the four named | nothing |
| `equality-three` | the rule before D149 (three names), read with today's names | the files that fail are exactly the three that hold the dated snapshots' hash of the Space's statistics | nothing |
| `three-required-fourth-free` | candidate; written here, on no branch | the three fail, the fourth may fail or pass, nothing else fails | nothing |
| `subset-of-four` | candidate; written here, on no branch | nothing outside the four fails; no file is required to fail | nothing |
| `equality-with-baseline` | a candidate where this analysis was written; since D211 was merged beside it, the rule `scripts/history_waiver_followup.py` carries, read file by file (D221) | the three fail, and the fourth fails exactly when it already failed on the commit before the removal | the four named files run on the commit as committed, before the removal (one more pytest run of four files) |
| `equality-with-baseline-by-test` | candidate; written here, on no branch | as equality-with-baseline, read test by test: every test that failed on the commit still fails, and every test the removal made fail is in one of the three | the four named files run on the commit as committed; the failing tests of the four files in both states, by full name (the record keeps file names only) |
| `clean-baseline-then-three` | candidate; written here, on no branch | none of the four fails on the commit before the removal, and exactly the three fail after it: every failure counted is one the removal made | the four named files run on the commit as committed; a close order in which the publish plan and the availability snapshot are taken before the rehearsal, not after it |
| `equality-with-derived-half` | candidate; written here, on no branch | the three fail, and the fourth fails exactly when the committed plan's derived half is not what the tree the removal leaves derives, asked of scripts/hf_publish.py directly | the dataset and the model staged once more on the tree the removal leaves, outside pytest |
| `floor-four-and-counterfactual` | the unmerged rule of the ninth and tenth waves (docs/WAIVER-RULE-DECISION.md) | the four must fail, and whatever failed must pass once the snapshots' record of the stale file is restated | the counterfactual: the failed files run twice more and the failed gates once more |
| `floor-three-and-counterfactual` | candidate; the unmerged rule with its floor lowered to the three | the three must fail, and whatever failed must pass once the snapshots' record of the stale file is restated | the counterfactual: the failed files run twice more and the failed gates once more |

## Every full rehearsal, under every rule

`h` holds, `R` does not hold, `?` not decidable (the rule needs something that run did not observe and no probe of its commit supplies). A probe's observations were taken afterwards and are not the run's.

| run | said then | fourth failed | not named and failed | `equality-four` | `equality-three` | `three-required-fourth-free` | `subset-of-four` | `equality-with-baseline` | `equality-with-baseline-by-test` | `clean-baseline-then-three` | `equality-with-derived-half` | `floor-four-and-counterfactual` | `floor-three-and-counterfactual` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `committed-record-8cb3747` (three names then) | holds | no | none | R | h | h | h | ? | ? | ? | ? | R | ? |
| `committed-record-dce33dc` (three names then) | holds | no | none | R | h | h | h | ? | ? | ? | ? | R | ? |
| `committed-record-af09baa` | holds | yes | none | h | R | h | h | h | h | R | R | ? | ? |
| `committed-record-15c0b50` | holds | yes | none | h | R | h | h | ? | ? | R | ? | ? | ? |
| `committed-record-dbeb797` | holds | yes | none | h | R | h | h | ? | ? | R | ? | ? | ? |
| `committed-record-722025f` | holds | yes | none | h | R | h | h | ? | ? | R | ? | ? | ? |
| `committed-record-995a911` | holds | yes | none | h | R | h | h | ? | ? | R | ? | ? | ? |
| `committed-record-824d2fb` | holds | yes | none | h | R | h | h | h | h | R | h | ? | ? |
| `full-run-2a376e0` (three names then) | does not hold | yes | `check-ci-runs-status`, `tests/test_ci_runs_status.py` | R | R | R | R | R | R | R | R | R | R |
| `committed-record-6124d48` | holds | yes | none | h | R | h | h | h | h | R | h | ? | ? |
| `not-held-run-34be031` | does not hold | no | `check-ci-runs-status`, `tests/test_ci_runs_status.py`, `typecheck` | R | R | R | R | R | R | R | R | R | ? |
| `not-held-run-8169b5e` | does not hold | no | none | R | h | h | h | h | h | R | h | R | ? |

## Controls: one run, edited

Each case is the observations of `not-held-run-8169b5e` and of the probe of its commit with one edit, made by program. They are constructions: no run on file is one of them, except where a case says so. The label says whether a rehearsal ought to hold there, and it is the construction's, written by the author of this page; a reader who labels a case otherwise reads the scores otherwise.

| case | label | `equality-four` | `equality-three` | `three-required-fourth-free` | `subset-of-four` | `equality-with-baseline` | `equality-with-baseline-by-test` | `clean-baseline-then-three` | `equality-with-derived-half` | `floor-four-and-counterfactual` | `floor-three-and-counterfactual` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `as-observed` | none | R | h | h | h | h | h | R | h | R | ? |
| `the-commit-was-clean` | should hold | R | h | h | h | h | h | h | h | R | ? |
| `a-core-file-passes` | must refuse | R | R | R | h | R | R | R | R | R | R |
| `a-snapshot-gate-passes` | must refuse | R | R | R | R | R | R | R | R | R | R |
| `nothing-fails` | must refuse | R | R | R | R | R | R | R | R | R | R |
| `a-fifth-file-fails` | must refuse | R | R | R | R | R | R | R | R | R | ? |
| `a-tracked-file-is-written` | must refuse | R | R | R | R | R | R | R | R | R | R |
| `the-removal-breaks-the-fourth-file` | must refuse | h | R | h | h | R | R | R | R | ? | ? |
| `the-plan-is-behind-and-the-fourth-fails` | should hold | h | R | h | h | h | h | R | h | ? | ? |
| `the-plan-is-behind-and-the-fourth-passes` | must refuse | R | h | h | h | R | R | R | R | R | ? |
| `the-plan-is-behind-and-the-removal-adds-a-test` | must refuse | h | R | h | h | h | R | R | h | ? | ? |

- `as-observed`: the run as it was; whether it ought to hold is the question, so it has no label.
- `the-commit-was-clean`: none of the four files fails on the commit, the three fail after the removal and the fourth passes in both: what the probe of the integrated head found on the four files.
- `a-core-file-passes`: one of the three files passes: a gate that stopped looking at the snapshots.
- `a-snapshot-gate-passes`: one of the two snapshot gates passes.
- `nothing-fails`: no target and no file fails: the snapshots did not notice the removal.
- `a-fifth-file-fails`: a gate and a test file outside the names fail, as in the thirteenth integration's first rehearsal.
- `a-tracked-file-is-written`: `make -k validate` wrote a tracked file.
- `the-removal-breaks-the-fourth-file`: the fourth file passed on the commit, the plan's derived half is the checkout's, and a test of the fourth file fails after the removal: a failure the removal caused that is not a stale snapshot.
- `the-plan-is-behind-and-the-fourth-fails`: the fourth file failed on the commit for a plan behind the tree and fails the same way after: the twelfth close's situation; the removal added nothing.
- `the-plan-is-behind-and-the-fourth-passes`: the fourth file failed on the commit for a plan behind the tree and passes after the removal: the file stopped looking.
- `the-plan-is-behind-and-the-removal-adds-a-test`: the fourth file failed on the commit in one test and after the removal fails in that test and in another: a new failure hidden inside a file that was already failing.

| rule | holds where the label says refuse | refuses where the label says hold | not decidable |
|---|---|---|---|
| `equality-four` | `the-removal-breaks-the-fourth-file`, `the-plan-is-behind-and-the-removal-adds-a-test` | `the-commit-was-clean` | none |
| `equality-three` | `the-plan-is-behind-and-the-fourth-passes` | `the-plan-is-behind-and-the-fourth-fails` | none |
| `three-required-fourth-free` | `the-removal-breaks-the-fourth-file`, `the-plan-is-behind-and-the-fourth-passes`, `the-plan-is-behind-and-the-removal-adds-a-test` | none | none |
| `subset-of-four` | `a-core-file-passes`, `the-removal-breaks-the-fourth-file`, `the-plan-is-behind-and-the-fourth-passes`, `the-plan-is-behind-and-the-removal-adds-a-test` | none | none |
| `equality-with-baseline` | `the-plan-is-behind-and-the-removal-adds-a-test` | none | none |
| `equality-with-baseline-by-test` | none | none | none |
| `clean-baseline-then-three` | none | `the-plan-is-behind-and-the-fourth-fails` | none |
| `equality-with-derived-half` | `the-plan-is-behind-and-the-removal-adds-a-test` | none | none |
| `floor-four-and-counterfactual` | none | `the-commit-was-clean` | `the-removal-breaks-the-fourth-file`, `the-plan-is-behind-and-the-fourth-fails`, `the-plan-is-behind-and-the-removal-adds-a-test` |
| `floor-three-and-counterfactual` | none | none | `the-commit-was-clean`, `a-fifth-file-fails`, `the-removal-breaks-the-fourth-file`, `the-plan-is-behind-and-the-fourth-fails`, `the-plan-is-behind-and-the-fourth-passes`, `the-plan-is-behind-and-the-removal-adds-a-test` |

## What adopting each rule changes

### `equality-four`

Changes:

- nothing

Then:

- no rehearsal of a tree on which the fourth file passes can hold; while that is so the committed record stays the twelfth close's and the two waiver test files that read it fail
- docs/CLOSE-CHAIN.md orders the rehearsal (phase 4) before the plan's retake (phase 7), so the plan a rehearsal meets is an earlier one: whether the fourth file fails then is whether the wave moved anything the plan's derived half holds, which is not a property of the removal

To go back: nothing to revert: it is the present state.

### `equality-three`

Changes:

- `SNAPSHOT_TESTS` loses the fourth name and the step's sentence says three
- tests/test_waiver_rule_decision.py pins the count of names and the two rules' constants; docs/WAIVER-RULE-DECISION.* is retaken

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- a later wave whose plan is behind the tree when the rehearsal runs (the twelfth close's situation) cannot hold, unless the close order takes the plan before the rehearsal

To go back: restore the name and the sentence; the record taken under three names is then refused by the equality with four and is retaken.

### `three-required-fourth-free`

Changes:

- the comparison at the rule's line becomes a floor of three and a ceiling of four; the sentence says so

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- the rehearsal no longer says anything about the fourth file, in either direction

To go back: restore the comparison; a record in which the fourth passed is refused again.

### `subset-of-four`

Changes:

- the comparison of files becomes a ceiling of four

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- a rehearsal in which no snapshot file fails holds, so long as the three targets fail

To go back: restore the comparison.

### `equality-with-baseline`

Changes:

- `rehearse_removal` runs the four named files in the scratch clone before the removal and records which fail
- the expected set is computed from that and the record carries it; the record gains a field, which its page and the tests of the rehearsal would have to read

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- each rehearsal costs one more run of four test files

To go back: restore the rule's file and its tests; the record is retaken under the restored rule, which cannot hold on a tree where the fourth file passes.

### `equality-with-baseline-by-test`

Changes:

- as equality-with-baseline
- the record keeps failing tests by full name in both states; the pattern that reads `FAILED` lines keeps the part after `::`

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- a parametrised test's name is part of the record, so renaming a case moves the record

To go back: as equality-with-baseline.

### `clean-baseline-then-three`

Changes:

- `rehearse_removal` runs the four named files in the scratch clone before the removal and refuses unless none fails; after the removal the three must fail and the fourth must pass
- the close order of docs/CLOSE-CHAIN.md moves: the push and the snapshots (its phases 6 and 7) come before the post-delete rehearsal (its phase 4), because on the commit that order rehearses today the snapshots are already behind
- `SNAPSHOT_TESTS` loses the fourth name; the record's schema gains the baseline

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- it is the only rule here under which a failure that was already there cannot be counted as the removal's
- the moved order is read from the table of docs/CLOSE-CHAIN.md and has not been run: whether the rehearsal's record leaves the snapshots current is not shown
- a rehearsal on a commit whose snapshots are behind is refused, whatever the removal does

To go back: restore the four files of the rule and the order; the record is retaken under the restored rule.

### `equality-with-derived-half`

Changes:

- `rehearse_removal` stages the dataset and the model in the scratch clone after the removal and asks scripts/hf_publish.py where the plan's derived half differs
- the expected set is computed from that; the record gains a field

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- the prediction and the fourth file's first test call the same functions, so the rule checks that pytest reports what the script computes and not a second derivation
- a fourth file that fails for any cause other than the derived half is refused

To go back: as equality-with-baseline.

### `floor-four-and-counterfactual`

Changes:

- the unmerged rule's four files, cut again for this line (docs/WAIVER-RULE-DECISION.md, the plan)

Then:

- it cannot hold on a tree where the fourth file passes: its floor is the four

To go back: restore the four files as at the integrated head.

### `floor-three-and-counterfactual`

Changes:

- the unmerged rule's four files, cut again, with the fourth name out of its floor

Then:

- one full rehearsal on the commit that carries the rule, then phases 4 to 17 of docs/CLOSE-CHAIN.md
- each rehearsal runs the failed files twice more and the failed gates once more
- on a tree where the plan's derived half is behind, restating the snapshots' record of the Space's statistics is not shown to cure the fourth file: no counterfactual has been observed on such a tree

To go back: restore the four files as at the integrated head.

Common to every change of rule: the committed record was taken under D149's sentence, and the two waiver test files fail until a rehearsal is retaken; the rule's change is one decision entry written before that rehearsal, because an entry written after it makes its record stale (D156, D197).

## Evidence files

| file | sha256 | origin |
|---|---|---|
| `docs/observations/waiver-rehearsal/followup-record-history.json` | `61d35edab64f8f5dbfbc21c378076ede70a1d5f5d89d397f44d4430f9a7b2ec0` | written by scripts/waiver_rule_decision.py harvest from git history (D187's package) |
| `docs/observations/waiver-rehearsal/w12-committed-record-6124d48.json` | `24beb4f458613af0b46db4a723ccd1f93b7a61dc88f9d0cd009cba5de9dcee5d` | byte for byte `git show 0f6c895:docs/HISTORY-WAIVER-FOLLOWUP.json`: the record the twelfth close committed, which is still the committed record |
| `docs/observations/waiver-rehearsal/w13-integration-run-1-34be031.json` | `1882ebdfe2cd4a6d99ad87156830fbfe8f8b53ee28c755f467ef781e14c0b961` | byte for byte the record the thirteenth integration's first rehearsal wrote and did not commit (its report's failed-rehearsal-1) |
| `docs/observations/waiver-rehearsal/w13-integration-run-2-8169b5e.json` | `70c32d1c07f4d5004a7aa40a0d0d1a20807a15c683e7ef7ef861e25ea56341ce` | byte for byte the record the thirteenth integration's second rehearsal wrote and did not commit (its report's failed-rehearsal-2) |
| `docs/observations/waiver-rehearsal/d178-full-run.json` | `85c769cfa73b4d9214aa0446a61dd0df081e3ef526f6b5a00a4f0e48c423ab26` | byte for byte from the unmerged tenth-wave branch (see docs/WAIVER-RULE-DECISION.md) |
| `docs/observations/waiver-rehearsal/fourth-file-probes.json` | `784ac845f32478ebd7ff5196150f93b34bef897e93a3407ed7f42d9ebe6d2bdc` | written by scripts/waiver_fourth_file_probe.py collect from this lane's probes |

## What this does not show

- which rule is right: every label of a control is its construction's, written by the author of this module
- that any candidate holds on a full rehearsal: none has been run under any of them, and no rule's code is changed
- anything about files other than the four named: a probe runs those four and never `make validate`
- that a probe of a commit, taken later in another scratch clone, is what the rehearsal of that commit would have observed
- that the fourth file can no longer fail for the removal: only that it did not on the trees probed

**NOT DECIDED.** Which rule the rehearsal uses is the owner's decision; no rule's code, name list or test was changed to write this page.
