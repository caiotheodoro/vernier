# vernier wave-22 integration — independent verification

**Verdict: `needs-fix`, not rejection.**

The wave-22 integration branch is real, pushed at the claimed exact head, based on the wave-21 integrated head, frozen-input clean, privacy/secret clean, scientifically well bounded, and materially better than wave 21. The fixture/cascade defect the wave-21 verifier reproduced is repaired: the verifier-named regression batch now passes. The interrupted second wave-21 rehearsal is harvested as interruption evidence, the two wave-21 hosted red runs are recorded and ledgered as red, the first wave-21 negative rehearsal is byte-pinned and composed, and the wave-22 full post-delete rehearsal retake is honestly preserved as completed negative evidence rather than success. Independently, the deterministic gate and the offline reproduction gate both pass at the exact head, and full strict mypy passes over 385 source files.

It is still not ready. The exact pushed head `186e405d145f3f3b142ad2335094414f607b0d23` has completed hosted validation and is red. Close-order execution is incomplete by design after the negative rehearsal. Independently, I found one new substantive reproducibility defect that the integration report did not disclose: the new wave-21 hostile-audit artifact is clone-object-database dependent. In a fresh full clone — the reproduction path the project itself documents — the committed audit JSON is not what its generator writes, `scripts/w21_integration_audit.py --check` exits 1, and the integration report's claimed 80-test focused batch is actually **79 passed, 1 failed**. This is not a reason to reject the integration, but it is a blocking repair before any future ready claim.

## 1. Harvest and verification method

No prior `/home/ubuntu/repos/w22-shared-work/vernier-verifier` directory existed, so there was no interrupted verifier checkout, log or process to harvest. I created a fresh direct clone from the remote, checked out `hillclimb/w22-integrated-vernier`, and did not edit or push anything. Unlike the wave-21 verifier clone, this clone has no `.git/objects/info/alternates`; `git fsck --connectivity-only` passes, so object identity here is physically independent as well as hash-exact.

I did not rerun full `make validate`: the exact head already has a completed hosted validation artifact, and the accepted heavy lane's preserved rehearsal already contains a 53-minute embedded validation run. Re-running that broad validation would duplicate existing heavyweight evidence on a shared VM. I instead ran narrower and serialized checks, plus the two strongest artifact gates locally:

- current and history secret scans;
- frozen/privacy/registered/prose/workflow/archive/cascade gates;
- the integration report's focused pytest batch and the verifier-named regression batch;
- focused and then full strict mypy;
- `make check-deterministic` and `make check-reproduction`, serially;
- direct GitHub API verification of the hosted runs and artifact download/hash.

Verifier logs are under `/tmp/w22-verifier-checks/`. A first deterministic invocation without `PYTHONPATH=src` was stopped early because the reused verifier environment had not installed the package; it was an environment mistake, left no tracked change, and is not used as evidence. The reported deterministic/reproduction results are the completed reruns with `PYTHONPATH=src`.

At the end of verification the checkout was clean at exact head `186e405d145f3f3b142ad2335094414f607b0d23`.

## 2. Branch, base, diff and checkpoint accounting

Verified exactly:

- local head: `186e405d145f3f3b142ad2335094414f607b0d23`;
- remote `origin/hillclimb/w22-integrated-vernier`: the same SHA;
- base `origin/hillclimb/w21-integrated-vernier`: `57f460fb3a802855eb807810be62fdbbe6125ee1`;
- range: 24 commits, 7 merge commits, 71 files changed, 8,199 insertions, 210 deletions — exactly the integration report's shape.

Every accepted worker head is an ancestor of the final head:

- `8e35577d18e8f330dc55d5c54c0f084a65872778` fixture repair;
- `54d7b06b7cb6dc66aac2a18148af0da518ed2bbf` interruption harvest;
- `017241a681e1b72c63170f231b066b582c351af8` strict red ledger;
- `93269ef0ff9eb66f3e113dc36a9395cc90d87767` negative-evidence composition;
- `6761e2f2b70dc63bc9a7bf7b38bbdaacaa268bf1` owner/publication cascade;
- `f60e7e96e4fe7052e79a12f27a2c8e20dfc59eff` negative rehearsal evidence;
- `a539e7ed4f0d74e2e3065385ae1dc79e6fc2f8ed` adversarial audit.

The rejected lanes `221f51050d6808d2c1a0bcdd1f4b5986ad70505f` and `3f31fd70f117374cf04ecd8e07ec74ce4dde4e6f` are present but not ancestors. The first changes only `tests/test_history_waiver_cleanup.py` by 22 lines; the second changes that test, `docs/DECISIONS.md`, and generated Space statistics. The rejection rationale as narrower duplicate fixture/close-order packaging is credible. The snapshot lane has no remote worker head beyond the wave-21 head visible here, consistent with rejection as empty/blocked.

All range commits use the normal repository author email. I found no AI attribution trailers.

## 3. Frozen inputs, privacy, secrets, publication and scientific framing

Frozen compliance is real at the exact head, not merely by inference:

- Direct diff from wave-20 base `8104946be5b91b0400ca157ff956a7d3e8ae935b` to HEAD is empty for `docs/PRE-REGISTRATION.md`, `docs/PREREG-V2.md`, `docs/PREREG-V2.md.sha256`, `docs/RUBRIC.md`, `data/membership`, `data/labels`, and `release/FROZEN-INPUTS.sha256`.
- A direct diff over every path in `docs/FROZEN.sha256` is empty.
- `make check-frozen` passes: 25 frozen files and 21 frozen inputs byte-match.

No file under `data/`, `results/`, `eval/`, `paper/`, `README.md` or `src/` changed in the wave-22 integration range. The only scientific-adjacent generated change is `space/public/data/stats.json`, and its diff is exactly four lines: decision count 291→300 and test count 2893→2927. Independent counting gives 300 `## D` headings and 2927 test functions, matching the file.

Privacy and secrets posture is strong:

- `docs/private/` is absent; no tracked `.env` or arXiv-action path exists.
- `make privacy-gate` passes, with the standing absent-private-content limitation.
- Current-tree secret scan passes over 991 tracked text files.
- `scripts/secret_scan.py --history` passes over 5,824 text blobs. It prints only the already waived negative fixture; no credential-shaped string is found.
- `scripts/privacy_gate.py --require-history` also exits 0, with the same absent-`docs/private` limitation.

No publication action is visible. No tag contains the head; `refs/pull/*` is empty. `docs/HF-PUBLISH-PLAN.json:51` has `credential_present: false` and line 602 has `uploaded: false`. `docs/AVAILABILITY.md:16-32` still says `paper-v2.1` is not deposited, the DOI is v2.0's, the Hub copies do not serve this checkout, and no v2.1 release files are uploaded.

Scientific framing remains honest. D300 explicitly says the integration is post hoc procedural composition only, decides no owner/waiver/held/publication/close question, and does not represent red runs as green (`docs/DECISIONS.md:8292`). It also correctly says the negative rehearsal is not success evidence and does not close the merged tree (`docs/DECISIONS.md:8298`). The owner dossier remains `decided: no`.

## 4. Positive checks independently reproduced

At exact head `186e405d145f3f3b142ad2335094414f607b0d23`:

- `make check-stale-prose check-prose-figures check-registered-boundaries check-ci-workflow check-close-chain check-postdelete-negative-evidence check-waiver-interruption-evidence check-w21-waiver-interruption-evidence check-postrepair-snapshot-rehearsal check-evidence-archive` — **passed**. Prose figures agree for 133 pins, 22 table cells, 182 paper macros, 75 anchored phrases and all 576 typed paper numbers. Registered locks and post-hoc/registered separation pass. Evidence archive passes with 204 objects; wave 21 is closed as observation evidence, not as successful validation, and `docs/HANDOFF.md:306-314` correctly says the archive predates wave 22.
- `python3 scripts/postdelete_execution_readiness.py --check` — current; no rehearsal run claimed.
- `python3 scripts/post_delete_cascade.py --check` — every cascaded artifact current.
- `python3 scripts/owner_publication_cascade.py --check` — every artifact current in dependency order.
- `python3 scripts/w20_integration_audit.py --check` — current.
- `python3 scripts/integration_report_wording.py --lint-report /home/ubuntu/repos/hillclimb-notes/w22-reports/vernier-integration.md` — passed.
- wave-20 and wave-21 integration-report finalization checks — passed.
- verifier-named regression batch — **5 passed in 25.86s**, including the previously failing cleanup apply-removal test, the post-delete scratch-path followup test, the owner preflight test, and two Space statistics controls.
- focused strict mypy over the six files named by the integration report — clean.
- full `make typecheck` — **Success: no issues found in 385 source files**. This is stronger than the integration report's focused typing evidence.
- `make check-deterministic` — **passed**: all 21 generators reproduce committed bytes; h6 prediction replay agrees exactly within stated tolerances; h2 raw-corpus replays and DINOv2 re-extraction remain explicitly not run.
- `make check-reproduction` — **passed**: all 20 offline steps regenerate committed files byte-for-byte, including the expected `card` exit-1 negative-result behavior.

The deterministic/reproduction results are significant positive evidence. They do not overcome hosted redness or the audit-artifact defect below.

## 5. Hosted validation independently verified

Using the GitHub API rather than the integration report:

- run `47742503708` is `completed/failure` at exact head `186e405d145f3f3b142ad2335094414f607b0d23`, created `2026-12-07T03:27:23Z`, updated `2026-12-07T03:30:42Z`;
- jobs: `validate` failed, `space` failed, `history` succeeded;
- the wave-21 runs are also confirmed as immutable red evidence: `47710021766` failed at `6469fa7840d6bdb78c087f94a07c99e7e6a60634`; `47716097675` failed at `57f460fb3a802855eb807810be62fdbbe6125ee1`.

I downloaded artifact `16025959894`, `validation-log-186e405d145f3f3b142ad2335094414f607b0d23`. Its zip is 2,088 bytes and sha256 exactly `99dcc2275642b6c9b4fba63140662b9be87c5877b5db174019b0c0911c182519`, matching the integration report. The enclosed `validate.log` starts at the exact head with a clean worktree, passes privacy, secret-scan, frozen-input, workflow and CI-observation gates, then stops at `check-ci-runs-status` because the committed run record still describes wave 21. It ends `validation-log-v2 rc=2`; it never reaches tests, typecheck, deterministic or reproduction gates. `Makefile:454` confirms that ordering.

The hosted space job log independently fails at `check_space_build`: current `space/public/data/stats.json` sha256 `7bb1339e...` differs from the plan's `14242789...`, and the runner used Node v22.23.5/npm 10.9.9 while the old plan recorded Node v24.22.2/npm 10.8.3. The integration report's hosted-red account is accurate.

## 6. Blocking finding B1 — the exact integration head is hosted-red

This remains decisive by itself. The newest run of the exact pushed head completed failure. The report does not greenwash that fact, but a branch with a red exact-head hosted run cannot be ready.

The redness is currently close-order currency debt rather than a completed scientific/content validation failure: validate stops before tests because the run record is stale, and space fails because the Space/HF plan is stale. Nevertheless the correct disposition is repair forward and obtain a later exact-head completed green validation, or a rigorously process-accepted red one. Neither exists now.

## 7. Blocking finding B2 — the new wave-21 audit artifact is not reproducible in a fresh full clone

This is the main new defect found by independent verification.

`scripts/w21_integration_audit.py:261-277` computes `checkpoint_rejection` by asking whether rejected wave-21 lane head `6b783a0b54144f104cde7d16c80542fe8ea6b65a` exists in the local object database. If present, it recomputes ancestry and a 27-file diff; if absent, it emits nulls. The committed artifact `docs/observations/w21-integration-audit/audit.json:2-11` records the absent-object shape:

- `rejected_head_object_present_in_this_clone: false`
- `rejected_head_is_ancestor: null`
- `rejected_lane_file_count: null`

In this fresh direct clone the object is present because ordinary `git clone` fetches all public branch refs, including `origin/hillclimb/w21/vernier-hosted-25failure-cluster-repair`. The generator therefore writes:

- `rejected_head_object_present_in_this_clone: true`
- `rejected_head_is_ancestor: false`
- `rejected_lane_file_count: 27`

Consequences reproduced at exact head:

```text
python3 scripts/w21_integration_audit.py --check
w21-integration-audit: docs/observations/w21-integration-audit/audit.json is not what the generator writes
rc=1
```

and the integration report's focused batch is not 80/80 here:

```text
FAILED tests/test_w21_integration_audit.py::test_the_committed_packet_is_current_and_says_what_it_is_not
1 failed, 79 passed in 50.26s
```

The failing assertion is exactly the byte-current artifact comparison at `tests/test_w21_integration_audit.py:42-44`.

This is not random flakiness; it is deterministic dependence on clone provenance. The integration machine still has an alternates pointer to the intentionally incomplete shared mirror, and that mirror lacks both the wave-22 head and the rejected wave-21 object (`cat-file` exits 128 there). Thus the audit was generated in a clone whose object database happened not to contain the rejected lane. The project's reproduction instructions tell a stranger to use a normal fresh clone (`docs/REPRODUCTION.md:20-31`), which does contain it. The generated artifact cannot be byte-current in both object databases.

The script even discloses the intended absent-object semantics in its challenge text (`scripts/w21_integration_audit.py:277`), but that does not solve the committed-fixed-point problem. A byte-pinned generated artifact cannot depend on whether an unrelated rejected branch object happens to be present. Either the clone-independent verdict must be computed from pinned inputs only, the object must be made a declared input/provenance artifact, or the clone-local rows must be removed from the committed byte comparison. Until then the integration report's statements that the w21 audit is current and that the 80-test batch passed are not true for the documented fresh-clone path.

## 8. Blocking finding B3 — close-order execution remains correctly incomplete after completed negative evidence

The heavy retake is real completed negative evidence, not an interruption and not success:

- `docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json:304-305` records `all_ok: false` and `validate_ran: true`.
- The post-delete file-shape step fails at lines 149-166: readiness JSON regenerated byte-identically and therefore did not appear as a moved file even though the cascade checker passed.
- The post-delete cascade shape step fails at lines 212-225: the cascade said every artifact current, but not every declared output path appeared in the moved-file list.
- The embedded validation step fails at lines 271-301: `6 failed, 3980 passed, 25 skipped`, with unexpected `tests/test_dinov2_reextraction.py` and `tests/test_w20_integration_audit.py` failures in addition to snapshot-currency classes; `typecheck` also fails because that worker environment lacked torch/transformers.
- The validation-log sha256 in the record (`177664aeb79be62796b3ae10751a567fddd87065bae43d76615313cc9657f13a`) matches the preserved log bytes exactly.

Because the run does not hold, the integration correctly stopped. No runbook rehearsal, owner-package retake, snapshots, owner dossier close retake, privacy absence, paper stamp or close record was executed. That is honest but incomplete.

Current refusals independently reproduced:

- `scripts/ci_red_history.py --check --strict` exits 1. The horizon is still `451b270679a9`; **21** commits after it are more than run-record changes, and the run record does not name wave 22 or run `47742503708`.
- `scripts/snapshot_freshness.py` exits 1: availability/HF snapshots still observe `space/public/data/stats.json` at `530cf1b012df`; HEAD is 71 commits past it.
- `scripts/check_release_metadata.py` exits 1 for the same stale availability snapshot.
- `scripts/close_chain.py status` exits 1, reports 9 records not of this checkout, and names `post-delete-rehearsal` next.
- `scripts/close_verifier_adversarial_audit.py --check` exits 1 with stale JSON/Markdown, which is part of the owed close-order cascade rather than a hidden defect.

This is disclosed in substance, but it is blocking readiness.

## 9. Wave-21 findings: honest dispositions

| wave-21 finding | wave-22 disposition verified here |
|---|---|
| B1 — exact wave-21 head hosted-red | **Honestly preserved as immutable red evidence.** Both runs are confirmed red through the GitHub API and are now in `docs/CI-RUNS.json`, `docs/CI-RED-HISTORY.json`, and the evidence archive. Neither is greenwashed. |
| B2 — fixture/cascade dependency defect | **Honestly addressed.** `tests/test_history_waiver_cleanup.py` now copies the declared readiness authority-input surface, and the two verifier-reproduced failing tests plus the owner preflight regression pass. |
| B3 — close-order incomplete | **Advanced honestly, not completed.** The interrupted second attempt is classified as interruption evidence; a full retake completed negatively; close execution correctly stopped. |
| N1 — first wave-21 negative evidence not mechanically composed | **Addressed for that record.** The w21 JSON is in `scripts/close_chain.py:79-91` and `scripts/waiver_owner_decision_package.py:61`; the pinned bytes exactly match the canonical files at `21d6d4d` (sha256 `20c50c96...` and `a7652c76...`). |
| N2 — shared bare mirror incomplete | **Intentionally preserved, but now consequential.** The mirror has wave-21 but lacks wave-22 and the rejected wave-21 object. That object absence is exactly why the integration machine and this fresh clone generate different w21-audit bytes (B2). |
| N3 — archived-evidence whitespace noise | **Intentionally preserved.** `git diff --check` noise in the range is confined to 11 lines of the preserved negative validate log and one line of the preserved interrupted preflight output. Normalizing them would falsify evidence. The final reconciliation commit itself is whitespace-clean. |
| N4 — deterministic/reproduction evidence scoped | **Intentionally preserved.** Both gates pass here, but both still omit h2 raw-corpus replays and DINOv2 re-extraction; the limitation is printed, not hidden. |
| N5 — verifier-clone object provenance shared | **Not repaired in the integration machine; independently improved here.** The integrator still uses alternates to the incomplete mirror. My verifier clone is a direct full clone with no alternates. That difference exposed B2. |
| report correction R1 — failure taxonomy/attribution | **Addressed in the wave-22 report.** It distinguishes hosted failure classes from post-removal rehearsal classes and correctly calls the final wave-21 fixture defect substantive. |

## 10. Accepted checkpoints: real improvements?

Mostly yes, with one defective audit implementation:

| checkpoint | assessment |
|---|---|
| waiver fixture dependency-contract repair | **Real improvement.** Regression tests pass; the scratch fixture now follows the declared contract rather than Python import reachability. |
| second post-delete interruption harvest | **Real improvement.** Both independent harvests classify the attempt `interrupted_before_completion`; stdout is empty (sha256 of zero bytes), the scratch post-removal head and clean state agree, and neither positive nor negative completion is claimed. |
| wave-21 red-run strict ledger completion | **Real procedural improvement.** GitHub confirms both runs red; both are in the run record, red ledger and archive. |
| first wave-21 negative-evidence composition/pinning | **Real improvement.** Bytes match the prior canonical evidence exactly; owner/close-chain evidence tuples include it; it remains classified as negative. |
| owner/postdelete/publication cascade endgame | **Real static fixed point.** Direct cascade checks pass, but this is not validation green and does not include the later close-verifier audit phase. |
| heavy post-delete rehearsal retake | **Real negative execution evidence, not a green improvement.** It is valuable because it completed and exposes the next repair-forward defects; it cannot count as close progress beyond stopping lawfully. |
| adversarial wave-21 integration audit | **Real intent, defective implementation.** It correctly widens the fixture diagnosis and composes evidence, but its clone-object-dependent output causes B2. |

## 11. Integration-report claim audit

Accurate or independently supported:

- branch/base/head, range shape, accepted/rejected checkpoint accounting;
- frozen-input, privacy, secret and no-publication posture;
- exact-head hosted run red, artifact sha256, validate stopping at `check-ci-runs-status`, and space failing the stale plan/build check;
- completed negative rehearsal classification and its major failure classes;
- deterministic and reproduction gates;
- regression batch, static cascades, evidence archive, prose/registered gates;
- owner/waiver/held/publication/close questions remaining NOT DECIDED.

Imprecise or false in the documented fresh-clone environment:

1. The claimed 80-test focused batch did not pass here: it is 79 passed, 1 failed because of B2. Consequently the claims that `w21_integration_audit --check` is current (`vernier-integration.md:100-105`) and that both wave-integration audits are current in D300 (`docs/DECISIONS.md:8300`) are clone-provenance contingent and false in a normal full clone.
2. The strict-red paragraph says 20 commits follow the ledger horizon (`vernier-integration.md:141`). At the final head the strict checker and `git rev-list` both count **21**. This appears to be a pre-final-commit count not retaken after the reconciliation commit. It is minor compared with B2 but should be corrected.
3. The report is otherwise careful not to claim green validation or close. The red/stale-state taxonomy is fundamentally honest.

## 12. Nonblocking findings

### N1 — the wave-22 negative retake is preserved but not yet in owner/close-chain evidence

`snapshot_claims.py:94` classifies the wave-22 negative markdown as dated negative evidence, but `scripts/close_chain.py:79-91` and `scripts/waiver_owner_decision_package.py:61` still carry only the wave-19 and first wave-21 negative records, not the wave-22 retake. Because close-order execution stopped before the owner package, this may be deliberate for now. Before any owner decision or close, the newest completed negative rehearsal should either be composed deliberately or its exclusion documented with the same care wave-21 N1 received.

### N2 — mirror/provenance debt is no longer merely cosmetic

The shared mirror remains incomplete. That was previously transparent nonblocking debt; now it materially explains the non-reproducible audit artifact. The repair need not mutate historical mirrors, but generation/validation must stop depending on accidental object presence.

### N3 — reproducibility remains scoped

This is intentional and disclosed: h2 raw-corpus replays and DINOv2 re-extraction are still not run in the offline deterministic/reproduction gates. Any reproduction claim must retain that scope limit.

### N4 — evidence-preserving whitespace noise remains

The noisy whitespace is confined to byte-preserved evidence artifacts. This is acceptable preservation, but generic whitespace checks must remain scoped.

### N5 — positive local gates are not exact-head hosted validation

Full typecheck, deterministic and reproduction evidence are strong local independent evidence, but the hosted exact-head run stops before those gates. They must not be cited as hosted validation.

## 13. Required next fixes before a ready verdict

Minimum credible sequence:

1. Repair the w21-audit provenance defect: make its committed output independent of incidental object-database contents, or explicitly supply/pin the rejected object evidence so every fresh clone generates the same bytes. Add a regression test that simulates both object-present and object-absent clones.
2. Correct the integration report's strict-red count from 20 to 21 or retake it at whatever head the next report describes.
3. Repair forward the defects in the completed negative rehearsal: post-removal moved-file/cascade shape mismatch and the post-removal w20-audit mismatch. Treat torch/transformers absence separately as environment provisioning, not as scientific content failure.
4. Only after those repairs, retake the full post-delete rehearsal at the then-current integration content head. Preserve failure as negative evidence; do not continue if it does not hold.
5. If it holds, execute runbook rehearsal, owner package, snapshots, owner dossier, run-record/red-ledger, close-verifier audit, privacy absence, paper stamp and close record in the encoded order.
6. Observe/archive/ledger wave-22 run `47742503708` as red in the lawful record/ledger phase.
7. Push the eventual candidate and obtain a completed exact-head hosted validation that is green, or a red outcome explicitly accepted by the project's process. No close claim before that.

## 14. Bottom line

This is not a reject case. The integration is honest in its main scientific and procedural framing, frozen-input clean, secret/privacy clean, careful with negative evidence, and materially repair-forward. Most accepted checkpoints are real improvements; the strongest scientific-artifact gates reproduce byte-for-byte at exact head.

It is also not ready. The exact head is hosted-red; close-order execution correctly stopped after a completed negative rehearsal; wave-22 red evidence is not yet ledgered; snapshots and close artifacts are stale; and the new hostile-audit artifact is not reproducible in the project's documented fresh-clone path. The correct disposition is **needs-fix**.
