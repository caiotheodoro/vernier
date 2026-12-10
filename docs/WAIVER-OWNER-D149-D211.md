# The waiver rehearsal's rule: D149 against D211, the owner's decision as a package

<!-- Rendered by scripts/waiver_owner_decision_package.py from docs/WAIVER-OWNER-D149-D211.json. Do not edit: tests/test_waiver_owner_decision_package.py fails if this file is not that rendering. -->

**This page decides nothing.** The waiver rehearsal's rule is the owner's (D157). The fourteenth integration changed it on its own authority (D211, D222) and said so; the fourteenth verifier carried the owner question as its nonblocking item 1. This page puts the two options side by side: every run on file read under both rules, the checkout's own check run on the records, the exact consequences of each option, and what each one's implementation already is. It does not delete the waiver branch, it does not edit `scripts/history_waiver_followup.py`, and no rule is chosen anywhere in it.

Rule in this checkout: **equality-with-baseline** — the owner's since D157; changed on the integration's authority in D211, openly reversible, not adjudicated.

## What is on file

- Runs on file: 20, of which 19 full rehearsals and 1 narrowed probe (not a rehearsal).
- Runs carrying their own baseline step: 8; runs whose baseline is inferred from a probe of the commit: 6; runs not decidable under D211 for want of any baseline: 6.
- Full runs holding under D149's equality: 7; under D211's conditional baseline: 5.
- Runs the two rules read differently: 3.
- Survivorship: a rehearsal's record is committed as the record only when it holds; the ones that did not hold are kept as observations or are in docs/DECISIONS.md as prose.

## Every run, under both rules

| run | rehearsed | said then | fourth failed | baseline | D149 equality | D211 conditional | the two |
|---|---|---|---|---|---|---|---|
| `committed-record-8cb3747` | `8cb3747` | holds | no | none observed | does not hold | not decidable | cannot be compared: one is not decidable |
| `committed-record-dce33dc` | `dce33dc` | holds | no | none observed | does not hold | not decidable | cannot be compared: one is not decidable |
| `committed-record-af09baa` | `af09baa` | holds | yes | tests/test_hf_dry_run.py (probe-inferred) | holds | holds | agree |
| `committed-record-15c0b50` | `15c0b50` | holds | yes | none observed | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-dbeb797` | `dbeb797` | holds | yes | none observed | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-722025f` | `722025f` | holds | yes | none observed | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-995a911` | `995a911` | holds | yes | none observed | holds | not decidable | cannot be compared: one is not decidable |
| `committed-record-824d2fb` | `824d2fb` | holds | yes | tests/test_hf_dry_run.py (probe-inferred) | holds | holds | agree |
| `full-run-2a376e0` | `2a376e0` | does not hold | yes | tests/test_hf_dry_run.py (probe-inferred) | does not hold | does not hold | agree |
| `committed-record-6124d48` | `6124d48` | holds | yes | tests/test_hf_dry_run.py (probe-inferred) | holds | holds | agree |
| `not-held-run-34be031` | `34be031` | does not hold | no | nothing failed (probe-inferred) | does not hold | does not hold | agree |
| `not-held-run-8169b5e` | `8169b5e` | does not hold | no | nothing failed (probe-inferred) | does not hold | holds | differ |
| `committed-record-b98baf3` | `b98baf3` | holds | no | nothing failed | does not hold | holds | differ |
| `not-held-run-94ca359` | `94ca359` | does not hold | no | nothing failed | does not hold | does not hold | agree |
| `not-held-run-9ab0a65` | `9ab0a65` | does not hold | no | nothing failed | does not hold | does not hold | agree |
| `not-held-run-6469fa7` | `6469fa7` | does not hold | no | nothing failed | does not hold | does not hold | agree |
| `not-held-run-6af3dc8` | `6af3dc8` | does not hold | no | nothing failed | does not hold | does not hold | agree |
| `not-held-run-172c797` | `172c797` | does not hold | no | nothing failed | does not hold | does not hold | agree |
| `committed-record-0717216` | `0717216` | does not hold | no | nothing failed | does not hold | does not hold | agree |
| `narrowed-probe-25ca148` | `25ca148` | holds | no | nothing failed | does not hold | holds | differ |

- `committed-record-8cb3747`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit f5004ad).
- `committed-record-dce33dc`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 2983cad).
- `committed-record-af09baa`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 4c335ab).
- `committed-record-15c0b50`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit c4d9dd7).
- `committed-record-dbeb797`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 0894b31).
- `committed-record-722025f`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit f1f9109).
- `committed-record-995a911`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit 2d2a3a2).
- `committed-record-824d2fb`: a full rehearsal whose record was committed as docs/HISTORY-WAIVER-FOLLOWUP.json. Source: docs/observations/waiver-rehearsal/followup-record-history.json (record commit a78e464).
- `full-run-2a376e0`: the one full rehearsal under the floor-and-counterfactual rule that ran to its end. Source: docs/observations/waiver-rehearsal/d178-full-run.json (removal_rehearsal). Not named and failed: check-ci-runs-status, tests/test_ci_runs_status.py.
- `committed-record-6124d48`: the twelfth close's rehearsal; its record is the committed one. Source: docs/observations/waiver-rehearsal/w12-committed-record-6124d48.json.
- `not-held-run-34be031`: the thirteenth integration's first rehearsal; its record was not committed. Source: docs/observations/waiver-rehearsal/w13-integration-run-1-34be031.json. Not named and failed: check-ci-runs-status, tests/test_ci_runs_status.py, typecheck.
- `not-held-run-8169b5e`: the thirteenth integration's second rehearsal; its record was not committed. Source: docs/observations/waiver-rehearsal/w13-integration-run-2-8169b5e.json.
- `committed-record-b98baf3`: the fourteenth close's rehearsal; its record is kept byte for byte here because the committed record has since been retaken. Source: docs/observations/waiver-rehearsal/w14-committed-record-b98baf3.json.
- `not-held-run-94ca359`: the fourteenth integration's first full rehearsal; its record was not committed (D222). Source: docs/observations/waiver-rehearsal/w14-integration-run-1-94ca359.json. Not named and failed: tests/test_history_waiver_followup.py.
- `not-held-run-9ab0a65`: the wave-19 integration's completed full rehearsal; it did not hold, so its record was not committed and is kept byte for byte here. Source: docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json. Not named and failed: tests/test_ci_held_owner_packet.py, tests/test_integration_report_wording.py, tests/test_postdelete_execution_readiness.py, tests/test_validation_log_hosted_artifact.py, tests/test_w17_red_run_ledgering_rehearsal.py, typecheck.
- `not-held-run-6469fa7`: the first wave-21 integration's completed full rehearsal; it did not hold, so its record was not committed and is kept byte for byte here. Source: docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.json. Not named and failed: tests/test_close_verifier_adversarial_audit.py, tests/test_heldrun_rehearsal_execution_readiness.py, tests/test_owner_publication_cascade.py, tests/test_validation_log_hosted_artifact.py, tests/test_w20_integration_audit.py.
- `not-held-run-6af3dc8`: the wave-22 post-delete rehearsal retake; it completed and did not hold, with post-delete shape failures before validation as well as validation failures, so its record was not committed and is kept byte for byte here. Source: docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json. Not named and failed: tests/test_dinov2_reextraction.py, tests/test_w20_integration_audit.py, typecheck. Failed before the validation step: apply-removal after the deletion, post-delete cascade.
- `not-held-run-172c797`: the wave-23 repaired post-delete rehearsal retake; it completed and did not hold, with the repaired pre-validation shape rows holding and validation failures remaining, so its record was not committed and is kept byte for byte here. Source: docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.json. Not named and failed: tests/test_ci_held_owner_packet.py, tests/test_close_verifier_adversarial_audit.py, tests/test_heldrun_rehearsal_execution_readiness.py, tests/test_w20_integration_audit.py.
- `committed-record-0717216`: the rehearsal whose record is the committed one today. Source: docs/HISTORY-WAIVER-FOLLOWUP.json. Not named and failed: tests/test_closeorder_rehearsal_precondition_cascade.py, tests/test_d347_allowlist_owner_packet.py, tests/test_focused_pytest_command_manifest_w26.py, tests/test_history_waiver_followup.py, tests/test_integration_report_wording.py, tests/test_postdelete_validation_log_precondition.py, tests/test_w20_integration_audit.py, tests/test_waiver_rehearsal_chain.py.
- `narrowed-probe-25ca148`: a narrowed run: two gates and four test files only; not a rehearsal and never the record. Source: docs/observations/waiver-rehearsal/w14-narrowed-probe-25ca148.json.

## The checkout's own check, run on the records

Not a reimplementation: `rule_problems` and its `removal_made` variant of `scripts/history_waiver_followup.py`, called on each record as committed. What is asked is consistency, not success: a problem is a record whose stated answer is not the one D211's rule gives on the same observations, a record with no baseline, or a record of a narrowed probe. A run that did not hold and said so is consistent and draws no problem.

- **the committed record** (docs/HISTORY-WAIVER-FOLLOWUP.json): before the removal the check answers 0 problem(s)
  on the tree the removal leaves it answers 0 problem(s)
- **the first wave-21 integration's completed not-held run** (docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.json): before the removal the check answers 0 problem(s)
  on the tree the removal leaves it answers 0 problem(s)
- **the fourteenth integration's first run** (docs/observations/waiver-rehearsal/w14-integration-run-1-94ca359.json): before the removal the check answers 0 problem(s)
  on the tree the removal leaves it answers 0 problem(s)
- **the thirteenth integration's second run** (docs/observations/waiver-rehearsal/w13-integration-run-2-8169b5e.json): before the removal the check answers 1 problem(s):
  - removal rehearsal: it was decided by D149's typed list and observed no baseline; the rule in this checkout is D211's. Run `make waiver-followup-rehearse`
  on the tree the removal leaves it answers 0 problem(s)
- **the twelfth close's record** (docs/observations/waiver-rehearsal/w12-committed-record-6124d48.json): before the removal the check answers 1 problem(s):
  - removal rehearsal: it was decided by D149's typed list and observed no baseline; the rule in this checkout is D211's. Run `make waiver-followup-rehearse`
  on the tree the removal leaves it answers 0 problem(s)
- **the wave-19 integration's completed not-held run** (docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json): before the removal the check answers 0 problem(s)
  on the tree the removal leaves it answers 0 problem(s)
- **the wave-22 completed not-held retake** (docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json): before the removal the check answers 0 problem(s)
  on the tree the removal leaves it answers 0 problem(s)
- **the wave-23 completed not-held repaired retake** (docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.json): before the removal the check answers 0 problem(s)
  on the tree the removal leaves it answers 0 problem(s)

## Statements this page stands on

Each computed; a statement that does not stand is printed as not standing.

1. Under D149's typed equality of four the committed record does not hold: three files failed on the tree the removal left, not four.  
   *Read from* docs/HISTORY-WAIVER-FOLLOWUP.json, read by wrd.equality_reading. *Stands:* yes. *Observed:* `{"files": ["tests/test_check_release_metadata.py", "tests/test_closeorder_rehearsal_precondition_cascade.py", "tests/test_d347_allowlist_owner_packet.py", "tests/test_focused_pytest_command_manifest_w26.py", "tests/test_hf_publish.py", "tests/test_history_waiver_followup.py", "tests/test_integration_report_wording.py", "tests/test_postdelete_validation_log_precondition.py", "tests/test_snapshot_freshness.py", "tests/test_w20_integration_audit.py", "tests/test_waiver_rehearsal_chain.py"], "reading": "does not hold", "validation_carried_forward": "no"}`
2. Under D211's conditional-baseline rule the committed record does not hold: its baseline failed in no test file, but the post-removal validation failed files beyond the three required snapshot files and that baseline.  
   *Read from* docs/HISTORY-WAIVER-FOLLOWUP.json, read by the rule with the record's own baseline step. *Stands:* yes. *Observed:* `{"baseline": {"failed": [], "source": "carried by the run's own baseline step"}, "files": ["tests/test_check_release_metadata.py", "tests/test_closeorder_rehearsal_precondition_cascade.py", "tests/test_d347_allowlist_owner_packet.py", "tests/test_focused_pytest_command_manifest_w26.py", "tests/test_hf_publish.py", "tests/test_history_waiver_followup.py", "tests/test_integration_report_wording.py", "tests/test_postdelete_validation_log_precondition.py", "tests/test_snapshot_freshness.py", "tests/test_w20_integration_audit.py", "tests/test_waiver_rehearsal_chain.py"], "reading": "does not hold", "validation_carried_forward": "no"}`
3. The checkout's own `check` accepts the committed record on this tree: `rule_problems` returns nothing for it.  
   *Read from* scripts/history_waiver_followup.py rule_problems, run on the committed record. *Stands:* yes. *Observed:* `{"carries_validation_forward": "no", "problems": [], "validate_ran": "yes"}`
4. Restoring D149 is two reverts of commits this clone holds (D211's code commit and D222's), and the typed equality is not in the tree today.  
   *Read from* git cat-file of the two commits; the source of scripts/history_waiver_followup.py. *Stands:* yes. *Observed:* `{"D211's code commit is in this clone's history and reverts in one step": "yes", "D222's commit is in this clone's history and reverts in one step": "yes", "the typed equality of four is implemented in this checkout": "no"}`
5. If D149 is restored, the fourteenth close's own record is refused by the restored check — the close of the fourteenth head unwinds, the waiver test files fail again, and no rehearsal can hold until one ends with the fourth file failing.  
   *Read from* docs/observations/waiver-rehearsal/w14-committed-record-b98baf3.json, read by wrd.equality_reading. *Stands:* yes. *Observed:* `{"files": ["tests/test_check_release_metadata.py", "tests/test_hf_publish.py", "tests/test_snapshot_freshness.py"], "reading": "does not hold"}`
6. The fourteenth integration's first full rehearsal does not hold under either rule, for a failure that is neither rule's: tests/test_history_waiver_followup.py failed on the tree the removal left, because the record the rehearsal started from was the twelfth close's.  
   *Read from* docs/observations/waiver-rehearsal/w14-integration-run-1-94ca359.json, read under both rules. *Stands:* yes. *Observed:* `{"d149": "does not hold", "d211": "does not hold", "files": ["tests/test_check_release_metadata.py", "tests/test_hf_publish.py", "tests/test_history_waiver_followup.py", "tests/test_snapshot_freshness.py"]}`
7. On every probed commit that carries the fourth file as it is since 3f5878d, the removal adds no failing test to the fourth file: the tests of it that fail before the removal are the tests that fail after it.  
   *Read from* docs/observations/waiver-rehearsal/fourth-file-probes.json, the chain of docs/WAIVER-EQUALITY-RULE-ANALYSIS.md. *Stands:* yes. *Observed:* `{"head-0cff556": {"after": [], "before": []}, "w12-rehearsed-6124d48": {"after": ["tests/test_hf_dry_run.py::test_the_committed_plans_derived_half_is_what_this_checkout_derives"], "before": ["tests/test_hf_dry_run.py::test_the_committed_plans_derived_half_is_what_this_checkout_derives"]}, "w13-rehearsed-34be031": {"after": [], "before": []}, "w13-rehearsed-8169b5e": {"after": [], "before": []}}`
8. On the probed commits where none of the fourth file's tests fails before the removal (the thirteenth wave's rehearsals and head), none fails after it either: on such trees no rehearsal can end with the four files D149 names. On the twelfth close's commit the file failed in both states, which is the only shape in which D149 can still hold — for a failure that is not the removal's.  
   *Read from* docs/observations/waiver-rehearsal/fourth-file-probes.json, the same probes. *Stands:* yes. *Observed:* `{"head-0cff556": {"after": [], "before": []}, "w12-rehearsed-6124d48": {"after": ["tests/test_hf_dry_run.py::test_the_committed_plans_derived_half_is_what_this_checkout_derives"], "before": ["tests/test_hf_dry_run.py::test_the_committed_plans_derived_half_is_what_this_checkout_derives"]}, "w13-rehearsed-34be031": {"after": [], "before": []}, "w13-rehearsed-8169b5e": {"after": [], "before": []}}`
9. On file there is at least one full run the two rules read differently, so the choice between them is not empty.  
   *Read from* the readings of every full run on file. *Stands:* yes. *Observed:* `{"divergent": ["not-held-run-8169b5e", "committed-record-b98baf3"]}`

## The options

### affirm-d211

the owner writes a dated entry adopting the conditional-baseline rule D211 implemented: the three required files must fail, the fourth fails if and only if it failed on the commit itself, observed by the rehearsal's baseline step. No code changes: it is the rule the checkout already carries.

**Exact consequences.**
- the fourteenth close's preserved record stays readable as holding under the adopted rule; the current committed negative rehearsal stays negative and gives no close-order admission, so a full validation retake of current content remains separate close-order work
- D222's disclosed one-place loosening stands with it: on the tree the removal leaves, a record taken under D149's list is not refused for having no baseline, because it cannot be rehearsed again there
- a failure of the conditional file that was already there before the removal is counted as expected and cannot be told from the removal's own work at file granularity: the rule reads files, not tests (the by-test variant of docs/WAIVER-EQUALITY-RULE-ANALYSIS.md is not adopted)
- the baseline is observed by the rehearsal itself, in its own scratch clone, on the same machine: a baseline that did not end as a pytest run ends, or that left the clone changed, gives no expectation and the step does not hold
- the thirteenth wave's first not-held run stays not held under it, as under D149: a gate and test files of the commit's own failed. The second reads differently: with a baseline inferred from the probe of its commit it reads holds, where D149 refused it — it was never committed, and the inference is a probe's, not what the rehearsal observed

**What it accepts that D149 refuses.** a rehearsal of a wave that moves nothing the publish plan's derived half holds, where the fourth file passes before and after the removal — the fourteenth wave's case, and by the probes every wave on a tree like this one

**What it refuses that D149 accepts.**
- a rehearsal where the fourth file fails only after the removal without having failed before it (D149 could not tell this case either: its equality is blind to direction, but it never faces the case because it requires the failure)
- a rehearsal where the fourth file failed before the removal and passes after it: the file stopped looking, and D211 alone of the two refuses it

**Reversal.** the owner's later entry reversing the adoption; then the reversal of D211 below. Until one is written the checkout does not move.

### restore-d149

the owner writes a dated entry reversing D211, then reverts D211's code commit and D222's commit. `SNAPSHOT_TESTS` is again compared for equality with the typed four; the baseline step, the narrowed probe and the scratch walk go.

**Exact consequences.**
- the fourteenth close's preserved validation evidence — three files failing, no fourth — is refused by the restored equality: tests/test_history_waiver_followup.py and tests/test_history_waiver_owner.py fail again, the close of the fourteenth head unwinds, and the head is red as the thirteenth was; the current committed negative rehearsal is refused under either rule and supplies no close evidence in both readings
- no new rehearsal can hold on a tree where the fourth file passes before the removal and after it, which the probes say is every probed commit of this tree since 3f5878d: the close stays blocked until a wave moves a file the publish plan's derived half holds — a property of the wave, not of the removal, which is the impossibility D212 states
- D222's loosening goes with D222: nothing is loosened, and nothing can hold either
- the kept runs under docs/observations/waiver-rehearsal/ stay; they are observations

**What it costs.** the fourteenth close, redone from phase 4 once a rehearsal can hold; the twelfth close's record pattern, in which the fourth file's failure was a retake that was due and not the removal's, becomes the only shape of a holding rehearsal again

**Reversal.** reverting the reverts restores D211 exactly as it is; the entries stay, as the record that the choice was made and unmade.

### neither

no entry is written: the rule the checkout carries stays D211's, adopted on the integration's authority and openly reversible, and the question stays on the owner's list. This is the state the fourteenth verifier's N1 describes.

**Exact consequences.**
- as affirm-d211 in the tree, with the authority question open
- every later wave rehearses under a rule the owner has not spoken on

**Reversal.** nothing to reverse: no entry was written and the tree is as the integration left it. The question stays open until the owner writes one of the two entries above.

## Implementation readiness

**affirm-d211** — in the tree today, each computed from the files:
- D222's variant for the tree the removal leaves is implemented: yes
- a narrowed probe exists that is never the record: yes
- check reads a committed record again by the rule and refuses one with no baseline: yes
- the baseline step is part of the rehearsal: yes
- the rule is implemented in scripts/history_waiver_followup.py: yes

Test files that hold it:
- tests/test_history_waiver_followup.py: present
- tests/test_history_waiver_owner.py: present
- tests/test_waiver_equality_rule_analysis.py: present
- tests/test_waiver_rule_baseline.py: present
- tests/test_waiver_rule_decision.py: present

**restore-d149** — what the restoration needs, computed from the tree and the clone's history:
- D211's code commit is in this clone's history and reverts in one step: yes
- D222's commit is in this clone's history and reverts in one step: yes
- the typed equality of four is implemented in this checkout: no

Neither option needs new machinery for the decision itself: the owner's word in this repository is a dated entry in docs/DECISIONS.md. What no entry can supply is the rehearsal a restoration requires: one full run of `make waiver-followup-rehearse` on the integrated head, under whichever rule stands, holding.

## What this page does not show

- which option is right: the rule is the owner's, and this page reads runs and code, nothing else
- that a probe-inferred baseline is what the rehearsal of that commit would have observed: the probe ran later, in another scratch clone, on four files and no gate
- that a rehearsal under a restored D149 can never hold again: only that it cannot on the trees probed, and that whether the fourth file fails is a property of the wave, not of the removal
- anything about the floor-and-counterfactual rule of the ninth and tenth waves or the other candidates of docs/WAIVER-EQUALITY-RULE-ANALYSIS.md: they are not the question the owner is asked, and those pages carry them
- that the narrowed probe is a rehearsal: it runs two gates and four files and cannot see a fifth file or another gate failing
- that validation evidence carried forward by a mechanics-only committed record is validation of that record's head: the carried source commit and observation are named, and the full retake remains owed

**NOT DECIDED.** The choice between D149's equality and D211's conditional baseline is the owner's. Nothing in this page or its record moves it; the waiver branch is not deleted and no rule is edited. This sentence is the last sentence of the page.
