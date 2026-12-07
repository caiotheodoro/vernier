# The waiver rehearsal's rule: the owner's decision, as a package

<!-- Rendered by scripts/waiver_rule_decision.py from docs/WAIVER-RULE-DECISION.json. Do not edit: tests/test_waiver_rule_decision.py fails if this file is not that rendering. -->

**This page decides nothing.** `scripts/history_waiver_followup.py rehearse-removal --validate` reads what fails in `make -k validate` on the tree the waiver's removal leaves. Two rules are compared here: *equality* with a typed list (`docs/DECISIONS.md` D149), which this checkout carried when this package was written, and *floor and counterfactual*, written twice on unmerged branches. Which one the rehearsal uses is the owner's decision. This page puts every run on file under both rules, says why the one full run of the second rule did not hold, and gives the next rehearsal as steps.

**Since this page was written the checkout's rule has changed** (`docs/DECISIONS.md` D211, adjusted in D222): it is D149's equality with one name, `tests/test_hf_dry_run.py`, expected to fail if and only if it failed on the commit itself before the removal. **That change was made on the integration's authority, not the owner's; this package does not adopt it.** Wherever this page speaks of *equality*, read that rule as D149 typed it; the readings below are of D149's rule and of the unmerged one, and no run on this page was read by D211's. The full runs D211 rests on are `docs/observations/waiver-rehearsal/w13-integration-run-*.json`.

Rule in this checkout: **equality-with-baseline**. Named gates: `check-hf-publish`, `check-release-metadata`, and `test`. Named test files: `tests/test_check_release_metadata.py`, `tests/test_hf_dry_run.py`, `tests/test_hf_publish.py`, `tests/test_snapshot_freshness.py`.

> In docs/observations/waiver-rehearsal/d171-terminated-run.json and docs/observations/waiver-rehearsal/d178-full-run.json, and in their file names, D171, D172, D178 and D179 are the entries of the unmerged branches that wrote them (readable in docs/DECISIONS.md at de0397c62f59). On this line those numbers are other entries. The files are kept byte for byte.

## What is on file

- Runs on file: 15.
- Committed records of the equality rule: 8, of which 8 were said to hold when committed and 6 fail exactly the names typed today (the others predate a name, and their readings in the table are with today's names, not what a rule said then).
- Full runs whose counterfactual was observed to its end: 1.
- Full runs that hold under floor and counterfactual: **0**.
- Runs on which both rules can be decided and compared: 6 (one of them the narrowed probe). Runs on which they differ: **0**.
- The full run took 2815 seconds from start to end, on a shared machine.
- Survivorship: a rehearsal's record is committed as the record only when it holds, so the committed records are not a sample of rehearsals: the ones that did not hold are in docs/DECISIONS.md as prose (D149, D170), in the two run files here, and in the preserved wave-19, first wave-21, wave-22 and wave-23 records docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json, docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.json, docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json and docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.json; these four wave-19/wave-21/wave-22/wave-23 records are read here as observations. The first two are classified in docs/POSTDELETE-NEGATIVE-EVIDENCE.md; the wave-22 and wave-23 retakes' detailed validation logs are preserved beside their records, and this comparison reads only the rule-decision shape, deciding nothing.

## Every run, under both rules

Each reading is `holds`, `does not hold` or `not decidable` (a statement of the rule was not observed in that run).

| run | rehearsed | said then | not named and failed | equality | floor and counterfactual | the two |
|---|---|---|---|---|---|---|
| `committed-record-8cb3747` | `8cb3747` | holds | none | does not hold | does not hold | not compared: the run predates a name typed today |
| `committed-record-dce33dc` | `dce33dc` | holds | none | does not hold | does not hold | not compared: the run predates a name typed today |
| `committed-record-af09baa` | `af09baa` | holds | none | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-15c0b50` | `15c0b50` | holds | none | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-dbeb797` | `dbeb797` | holds | none | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-722025f` | `722025f` | holds | none | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-995a911` | `995a911` | holds | none | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-824d2fb` | `824d2fb` | holds | none | holds | not decidable | cannot be compared: one is not decidable |
| `terminated-run-81b5682` | `81b5682` | not decidable | none | not decidable | not decidable | cannot be compared: one is not decidable |
| `narrowed-probe-2a376e0` | `2a376e0` | holds | none | holds | holds | agree |
| `full-run-2a376e0` | `2a376e0` | does not hold | `check-ci-runs-status`, `tests/test_ci_runs_status.py` | does not hold | does not hold | agree |
| `not-held-run-9ab0a65` | `9ab0a65` | does not hold | `tests/test_ci_held_owner_packet.py`, `tests/test_integration_report_wording.py`, `tests/test_postdelete_execution_readiness.py`, `tests/test_validation_log_hosted_artifact.py`, `tests/test_w17_red_run_ledgering_rehearsal.py`, `typecheck` | does not hold | does not hold | agree |
| `not-held-run-6469fa7` | `6469fa7` | does not hold | `tests/test_close_verifier_adversarial_audit.py`, `tests/test_heldrun_rehearsal_execution_readiness.py`, `tests/test_owner_publication_cascade.py`, `tests/test_validation_log_hosted_artifact.py`, `tests/test_w20_integration_audit.py` | does not hold | does not hold | agree |
| `not-held-run-6af3dc8` | `6af3dc8` | does not hold | `tests/test_dinov2_reextraction.py`, `tests/test_w20_integration_audit.py`, `typecheck` | does not hold | does not hold | agree |
| `not-held-run-172c797` | `172c797` | does not hold | `tests/test_ci_held_owner_packet.py`, `tests/test_close_verifier_adversarial_audit.py`, `tests/test_heldrun_rehearsal_execution_readiness.py`, `tests/test_w20_integration_audit.py` | does not hold | does not hold | agree |

- `committed-record-8cb3747`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit f5004ad). pytest: 5 failed, 1484 passed, 8 skipped.
  Named today and not failing there: `tests/test_hf_dry_run.py`.
- `committed-record-dce33dc`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 2983cad). pytest: 5 failed, 1652 passed, 9 skipped.
  Named today and not failing there: `tests/test_hf_dry_run.py`.
- `committed-record-af09baa`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 4c335ab). pytest: 9 failed, 1811 passed, 11 skipped.
- `committed-record-15c0b50`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit c4d9dd7). pytest: 10 failed, 1889 passed, 12 skipped.
- `committed-record-dbeb797`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 0894b31). pytest: 10 failed, 1954 passed, 12 skipped.
- `committed-record-722025f`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit f1f9109). pytest: 10 failed, 2162 passed, 20 skipped.
- `committed-record-995a911`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 2d2a3a2). pytest: 9 failed, 2387 passed, 20 skipped.
- `committed-record-824d2fb`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit a78e464). pytest: 10 failed, 2533 passed, 20 skipped.
- `terminated-run-81b5682`: a full rehearsal under the floor-and-counterfactual rule, terminated from outside during its counterfactual; it wrote no record and its kept log was parsed. Source: docs/observations/waiver-rehearsal/d171-terminated-run.json. pytest: 9 failed, 2209 passed, 24 skipped.
- `narrowed-probe-2a376e0`: a narrowed run: two gates and four test files only. Not a rehearsal; it says nothing of the rest of `make validate`. Source: docs/observations/waiver-rehearsal/d178-full-run.json (narrowed_probe_before_it). pytest: 9 failed, 99 passed, 2 skipped.
- `full-run-2a376e0`: the one full rehearsal under the floor-and-counterfactual rule that ran to its end. Source: docs/observations/waiver-rehearsal/d178-full-run.json (removal_rehearsal). pytest: 10 failed, 2432 passed, 24 skipped.
- `not-held-run-9ab0a65`: the wave-19 integration's completed full rehearsal under D211's equality-with-baseline rule; it did not hold, so its record was left uncommitted and is preserved byte for byte here. Source: docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json. pytest: 17 failed, 3854 passed, 25 skipped.
  Named today and not failing there: `tests/test_hf_dry_run.py`.
- `not-held-run-6469fa7`: the first wave-21 integration's completed full rehearsal under D211's equality-with-baseline rule; it did not hold, so its record was left uncommitted and is preserved byte for byte here. Source: docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.json. pytest: 12 failed, 3972 passed, 26 skipped.
  Named today and not failing there: `tests/test_hf_dry_run.py`.
- `not-held-run-6af3dc8`: the wave-22 post-delete retake's completed full rehearsal under D211's equality-with-baseline rule, with post-delete shape failures before its validation step; it did not hold, so its record was left uncommitted and is preserved byte for byte here. Source: docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json. pytest: 6 failed, 3980 passed, 25 skipped.
  Named today and not failing there: `tests/test_hf_dry_run.py`.
- `not-held-run-172c797`: the wave-23 repaired post-delete retake's completed full rehearsal under D211's equality-with-baseline rule, with the repaired pre-validation shape rows holding and validation failures remaining; it did not hold, so its record was left uncommitted and is preserved byte for byte here. Source: docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.json. pytest: 8 failed, 4013 passed, 25 skipped.
  Named today and not failing there: `tests/test_hf_dry_run.py`.

## Why the full run did not hold

The chain stands: **yes**. Whose failure: **the commit rehearsed: not the removal's, not either rule's**.

1. The commit rehearsed has a merge commit between the commit its run record is of and itself.  
   *Read from* docs/observations/waiver-rehearsal/cause-reproduction.json: commits.rehearsed.merges_since_the_run_record. *Stands:* yes. *Observed:* `{"commit": "2a376e065786759519fe8eb6299ec72699e31af2", "run_record_is_of": "775d3100e00c09f666ca6fae1ed82857b109559b", "merge_commits": ["53d3d53ce227fa341e5bd25acdac8e7c0ff56388"]}`
2. `make check-ci-runs-status` refuses on that commit as committed, with no removal applied: the handoff's generated block does not say the record predates an integration.  
   *Read from* docs/observations/waiver-rehearsal/cause-reproduction.json: commits.rehearsed.gate; docs/observations/waiver-rehearsal/d178-full-run.json: same_gate_on_the_commit_rehearsed_before_any_removal. *Stands:* yes. *Observed:* `{"exit": 2, "last_line": "ci-runs-status: REFUSING: docs/HANDOFF.md does not say what is true of docs/CI-RUNS.json at this commit. It should read:"}`
3. The chain's list of gates to ask before a slow step already named `check-ci-runs-status` on that commit, and only `waiver_rehearsal_chain.py run` asks it. The rehearsal was started by the rehearsal command itself, which asks nothing first.  
   *Read from* docs/observations/waiver-rehearsal/cause-reproduction.json: commits.rehearsed.chain_cheap_gates; docs/observations/waiver-rehearsal/d178-full-run.json: generated_by. *Stands:* yes. *Observed:* `{"chain_cheap_gates": ["check-ci-runs-status", "check-paper-rc-status", "check-registered-boundaries", "check-evidence-archive"], "started_by": "python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log <scratch>"}`
4. Every step of the rehearsal before `make -k validate` was as expected: the removal itself did what it says.  
   *Read from* docs/observations/waiver-rehearsal/d178-full-run.json: removal_rehearsal.steps. *Stands:* yes. *Observed:* `{"steps_before_validate": 12, "as_expected": 12}`
5. On the tree the removal leaves, the named gates and files failed, and so did that one gate and the test file that asks the same question.  
   *Read from* docs/observations/waiver-rehearsal/d178-full-run.json: removal_rehearsal.steps[validate].observed. *Stands:* yes. *Observed:* `{"not_named_and_failed": ["check-ci-runs-status", "tests/test_ci_runs_status.py"], "pytest": ["10 failed, 2432 passed, 24 skipped"]}`
6. The counterfactual ran to its end. Brought up to the tree, the snapshots cured every named failure and did not cure that gate or that file; the tree was restored.  
   *Read from* docs/observations/waiver-rehearsal/d178-full-run.json: removal_rehearsal.steps[validate].observed.counterfactual. *Stands:* yes. *Observed:* `{"still_failing_after_the_restatement": ["check-ci-runs-status", "tests/test_ci_runs_status.py"]}`
7. Both rules refuse the run, each for that failure and for nothing else.  
   *Read from* computed here from the same observations; the file's under_d149_equality and under_d178_rule say the same. *Stands:* yes. *Observed:* `{"equality": "does not hold", "floor-and-counterfactual": "does not hold"}`
8. One command cures the gate: on the branch's later commit, where `make ci-runs-status` had regenerated the block, `make check-ci-runs-status` passes. No rehearsal was run on that commit.  
   *Read from* docs/observations/waiver-rehearsal/cause-reproduction.json: commits.block_regenerated.gate. *Stands:* yes. *Observed:* `{"commit": "de0397c62f59c98ea96b8de046d6b06e12892120", "exit": 0, "last_line": "ci-runs-status: the record predates an integration, and the handoff says so"}`

## Where the two rules differ: constructed cases

No run on file is one of these. Each is the full run's observations with one edit, made by program, so that the rules can be seen side by side on the situations they were written for. They are not evidence that such a tree has existed.

| case | equality | floor and counterfactual | outcome |
|---|---|---|---|
| `constructed-fifth-failure-absent` | holds | holds | both rules hold |
| `constructed-fifth-file-holds-a-snapshot` | does not hold | holds | floor-and-counterfactual holds, equality refuses |
| `constructed-named-file-fails-for-another-cause` | holds | does not hold | equality holds, floor-and-counterfactual refuses |
| `constructed-named-file-passes` | does not hold | does not hold | both rules refuse |
| `constructed-tracked-file-written` | does not hold | does not hold | both rules refuse |

- `constructed-fifth-failure-absent`: the full run had the commit rehearsed passed its own gates: the failure the restatement did not cure is taken out. Edit: the uncured gate and test file removed from what failed and from the counterfactual.
- `constructed-fifth-file-holds-a-snapshot`: a test file that is not named fails and the restatement cures it: a new file that holds a snapshot to the tree, as tests/test_hf_dry_run.py was before D149 named it. Edit: the uncured failure kept as a failure, and recorded as passing after the restatement.
- `constructed-named-file-fails-for-another-cause`: exactly the named gates and files fail, and one named file still fails after the restatement: a failure that is not the snapshots' inside a file that is named. Edit: the uncured failure removed, then the first named file recorded as still failing after the restatement.
- `constructed-named-file-passes`: one named file does not fail: a gate that stopped looking. Edit: the uncured failure removed, then the first named file removed from what failed.
- `constructed-tracked-file-written`: what failed is exactly what is named and `make -k validate` wrote a tracked file. Edit: the uncured failure removed, then one tracked file recorded as written.

## The options

### `keep-equality`

D149's rule stays. Nothing is merged.

Needs:

- nothing to run beyond what every decision entry already costs (D156): the chain retakes the record

Costs:

- a new test file that holds a snapshot to the tree makes every rehearsal refuse until an entry adds its name, as D149 did for the fourth
- a failure with another cause inside a named file is accepted: equality reads names and not causes (the constructed case below)

Reversal: none needed: it is the present state.

### `adopt-floor-and-counterfactual`

The unmerged rule replaces equality, after one full rehearsal holds under it on the commit that carries it.

Needs:

- the rule's four files brought onto the integrated head without a merge commit, or with `make ci-runs-status` run and committed after one
- its entry's number taken from this line (the files say D178, which is another entry here)
- `preflight --rule floor-and-counterfactual` ending in GO on the commit to be rehearsed
- one full rehearsal run to its end, not stopped from outside, whose record holds; the record committed alone, with no entry after it

Costs:

- the committed record, which is of the equality rule, is refused by `make waiver-followup-check` from the commit that carries the rule until that rehearsal's record replaces it
- each rehearsal runs the failed files twice more and the failed gates once more (the counterfactual)
- what the restatement cures is accepted without a name: a failure cured by it is taken to be the snapshots', which is the rule's assumption and not a finding

Reversal: restore the four files as at the integrated head and retake the record under equality.

### `preflight-before-every-rehearsal`

Independent of the rule: no full rehearsal is started on a commit `preflight` does not pass. It can be taken with either option above.

Needs:

- nothing: `make waiver-rehearsal-preflight` is in this tree; it is not a prerequisite of `make validate` and changes no rule

Costs:

- the cheap gates are run once more before each rehearsal; with a baseline, one `make -k validate` log of the commit itself is needed

Reversal: do not run it.

`python3 scripts/waiver_rule_decision.py template <option>` prints the skeleton of the entry the owner writes.

## The next rehearsal, as steps

For the second option. Nothing here was run to write this page except the cheap gate of the causal chain.

1. `git switch -c <branch> <the integrated head>`  
   a line with no merge commit of its own. Writes: nothing tracked.
2. `git checkout 2a376e065786 -- scripts/history_waiver_followup.py tests/test_history_waiver_followup.py tests/test_history_waiver_owner.py tests/test_waiver_rehearsal_rule.py`  
   the rule's four files as rehearsed. `preflight` says whether the three that exist here are still byte-identical to the base those were cut from; if not, the rule has to be cut again by hand and this plan does not cover it. Writes: scripts/history_waiver_followup.py tests/test_history_waiver_followup.py tests/test_history_waiver_owner.py tests/test_waiver_rehearsal_rule.py.
3. `append the rule's entry to docs/DECISIONS.md under the next free number; replace the rule's own references to its entry (it says D178) in the four files; make space-stats; git commit`  
   one entry, before the rehearsal: an entry appended after it makes the record stale (D156). Writes: docs/DECISIONS.md, the four files, space/public/data/stats.json.
4. `make check-ci-runs-status || (make ci-runs-status && git commit -am 'handoff: run-record block regenerated')`  
   the step the tenth wave's run lacked (causal chain, links 1 to 3). Writes: docs/HANDOFF.md, only if the gate refused.
5. `python3 scripts/waiver_rule_decision.py baseline --from-log <a kept `make -k validate` log of this commit> --commit $(git rev-parse HEAD) --out <a file outside the tree>`  
   optional and the only complete answer: what already fails on the commit before any removal. Without it `preflight` asks the cheap gates only and says so. Writes: nothing tracked.
6. `make waiver-rehearsal-preflight RULE=floor-and-counterfactual LOG=<a file outside the tree> [BASELINE=<step 5's file>]`  
   GO or NO-GO, with the reason. Stop on NO-GO. Writes: nothing.
7. `make waiver-chain-narrow`  
   minutes: the waiver's own test files on the tree the removal leaves. A probe, not a record. Writes: nothing tracked.
8. `python3 scripts/history_waiver_followup.py rehearse-removal --validate --keep-log <a file outside the tree>`  
   the one long run. One process; it shows no CPU time of its own while its children work and must not be stopped from outside. Writes: docs/HISTORY-WAIVER-FOLLOWUP.{json,md}.
9. `python3 scripts/waiver_rule_decision.py read-run docs/HISTORY-WAIVER-FOLLOWUP.json`  
   both rules applied to the run, and which of the outcomes below it is. Writes: nothing.

What is done with the result, decided before the run:

| outcome | what it means | then |
|---|---|---|
| both rules hold | the unmerged rule has held on a full run, which is the condition five integrations named. It does not show the rules differ: on such a tree they accept the same thing | commit the record alone. The choice between the rules is then the owner's, on the constructed cases and the costs, not on this run |
| both rules refuse | something failed that is not the snapshots'. Read `not_named_and_failed` and the counterfactual's residue; ask whether the commit itself fails the same gate | do not commit the record as the record; keep it under docs/observations/waiver-rehearsal/; restore the equality rule's files |
| floor-and-counterfactual holds, equality refuses | a file that is not named failed and the restatement cured it: the first observed case of the rules differing, in the direction the unmerged rule was written for | commit the record; the owner decides with an observed case in hand |
| equality holds, floor-and-counterfactual refuses | exactly the named failed and the restatement did not cure one of them: a failure equality cannot see | do not commit the record as the record; the failure is to be explained before either rule is trusted on this tree |

## Evidence files

| file | sha256 | git blob | origin |
|---|---|---|---|
| `docs/observations/waiver-rehearsal/d171-terminated-run.json` | `41b72d400daf9ab93ec979b318dbaa9068505975365b01a705f331d94d14a886` | `02bb10e8d35422c1b5d3245aeb4f4a3dc4822b7a` | byte for byte from hillclimb/w10/vernier-waiver-d149-full-rehearsal at de0397c62f59c98ea96b8de046d6b06e12892120 |
| `docs/observations/waiver-rehearsal/d178-full-run.json` | `85c769cfa73b4d9214aa0446a61dd0df081e3ef526f6b5a00a4f0e48c423ab26` | `fc7861c74fc61e313c6acee47ff6abff2f91eb56` | byte for byte from hillclimb/w10/vernier-waiver-d149-full-rehearsal at de0397c62f59c98ea96b8de046d6b06e12892120 |
| `docs/observations/waiver-rehearsal/followup-record-history.json` | `61d35edab64f8f5dbfbc21c378076ede70a1d5f5d89d397f44d4430f9a7b2ec0` | `d375e06c43ca1be9368a3ec40080ba4d45de05d8` | written by this script from git history or from scratch worktrees |
| `docs/observations/waiver-rehearsal/cause-reproduction.json` | `0680b3a0bc43a1dbe62aa8cd40019b6002fabab41b012d1b845659eecdf72b68` | `d72f37e64eb1386a81b0bd15e803559a3f5d8c5a` | written by this script from git history or from scratch worktrees |
| `docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json` | `4ff4f812890bf6d2c7184114240ea78b7f9341be3a3acd0efe03530995bad04d` | `601c963f5e4a2110c60d49d3accc7fee0cb926af` | the wave-19 integrator checkout's exact uncommitted record after a rehearsal that did not hold |
| `docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.json` | `20c50c9642ef4451a575bb2d680ffeae5c72e0b47663ee65f0dc757114de7f0b` | `f0801dce346851cc7e0cdb0c5cc4fb1bfef4bbc0` | the exact uncommitted record after the completed first wave-21 integration rehearsal that did not hold |
| `docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json` | `54c773d3b78ab07c8899e368216ef6d3b6a38ac57e0889675cb49c1ce8c44be9` | `e2900ca87b2fc731b8254681c067ed78298e6878` | the exact uncommitted record after the completed wave-22 post-delete rehearsal retake that did not hold |
| `docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.json` | `4778e2b47d4fe234b81eb6753581ed574645306ec2255442a841bbf2226ec5ad` | `0a01b309b87f01132e3dd44ea0d133f384990f90` | the exact copied record after the completed wave-23 repaired post-delete rehearsal retake that did not hold |

## What this does not show

- that the unmerged rule holds on a full run: none has
- that the two rules differ on any tree that has existed: the constructed cases are edits of one run's observations
- that a failure the restatement cures is harmless, or that a retake of the snapshots would write what the restatement wrote
- anything about the hosts the snapshots describe
- that the commit rehearsed had no other failure of its own: one was found because it surfaced; `baseline` is the question that would have asked
