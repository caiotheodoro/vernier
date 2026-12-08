# vernier wave-26 integration — independent verification

**Verdict: `needs-fix`, not rejection.**

The wave-26 integration branch is real, pushed at the claimed exact head, based exactly on the wave-25 integrated head, frozen-input clean, secret/privacy clean, scientifically narrow, and materially repair-forward. I independently reproduced the central positive claims that are feasible offline: strict typecheck passes 411 files; the deterministic offline artifact gate passes; the exact harvested 574-test affected-surface batch reproduces **23 failed, 551 passed** with the same failure positions as the integration log; the fresh Space build matches the publish plan byte-for-byte; the fixed-point gates the integration names are current; and the owner/publication questions remain NOT DECIDED.

The branch is not ready and cannot be represented as ready. The affected-surface test batch is honestly red; no green exact-head hosted validation exists or is claimed; close execution remains stopped before post-delete rehearsal; the evidence archive is structurally open for wave 25; the held-run in-history rehearsal is deliberately stale; the strict red ledger stops 29 non-ledger commits behind HEAD; and the availability snapshot is stale. These are not hidden defects — D329 states most of them explicitly at `docs/DECISIONS.md:8797` — but they are incompatible with close readiness.

One integration-report claim is false in letter: `git diff --check b4f11d8..HEAD` did **not** pass at the final head. It exits 2 with 36 trailing-whitespace findings, all in byte-preserved evidence files. The substantive whitespace debt is therefore intentional evidence preservation, not concealed scientific corruption, but the report's sentence at `vernier-integration.md:96` is wrong.

## 1. Harvest and verification method

No prior `/home/ubuntu/repos/w26-shared-work/vernier-verifier` directory existed, so there was no interrupted verifier checkout, verifier log, or verifier process to harvest. I created a fresh direct clone from the GitHub proxy remote, checked out `hillclimb/w26-integrated-vernier`, made no commits or pushes, and left no tracked or untracked status entries after cleanup. The clone has no `.git/objects/info/alternates`.

Before rerunning anything I inspected the existing wave-26 integration residue. There was no running vernier pytest/typecheck/validation process. I harvested:

- `/tmp/changedtests`, the 15-file changed-test list used by the integrator;
- `/tmp/w26-final-focused-pytest.log`, the integrator's final 574-test log;
- the surviving process-display text at `/home/ubuntu/.devin-files/devin-remote-0.37.179-overflows-1000/shell-71a666-9d30fc921576a712/content.txt:21`, which preserved the exact extra nine test files in the integrator's 24-file batch.

I copied that exact composition to `/tmp/w26-verifier-checks/exact-focused-tests.txt` before rerunning it. I did not restart `make validate` or the broad test suite. Heavyweight or multi-minute checks were run serially in this lane. Verifier logs are under `/tmp/w26-verifier-checks/`.

Environment note: I reused the already provisioned Python 3.11.18 torch-capable environment at `/home/ubuntu/repos/w26-shared-work/vernier-HEAVY_ALLOWED-postdelete-environment-torch-rehearsal/.venv`. The verifier checkout's `src/vernier` git tree hash and the reusable checkout's are identical (`92c718b537f47c2bd1722251800103be4f502951`), and pytest's `pythonpath = [".", "src"]` makes the test-run imports local to the verifier checkout; scripts were invoked from the verifier checkout. This is dependency reuse, not use of another tree's scientific source.

A first fresh `npm ci` hit machine-wide `ENOSPC` and is not counted against the branch. After removing the partial install and after disk space recovered, a genuinely fresh `npm ci && npm run build` passed. A package-lock-hash-checked symlinked-dependency build also passed earlier; the final result below uses the fresh install, not the symlink workaround.

## 2. Branch, base, diff and checkpoint accounting

Verified exactly at 2026-12-08T18:06:56Z:

- local HEAD: `408fc4f6f8317791549c630a36b35492d2ce1251`;
- remote `refs/heads/hillclimb/w26-integrated-vernier`: the same SHA;
- remote/base `refs/heads/hillclimb/w25-integrated-vernier`: `b4f11d827b61c192adc3b5fddb030d969a6268ed`;
- range: 30 commits, 121 files changed, 11,641 insertions, 420 deletions;
- surface: 87 `docs/` files, 16 `scripts/` files, 15 `tests/` files, plus `Makefile`, `pyproject.toml`, and `space/public/data/stats.json`.

All nine accepted exact worker heads are ancestors of the final head, checked independently with `git merge-base --is-ancestor`:

- `1052f509313fe4e14f4aeac50f3c15b59c1485ef` — wave-25 exact hosted red-run harvest;
- `7af26efdd7df623784acd81a8bc327419d075f63` — post-delete negative rehearsal evidence;
- `8a8f94a297a810669396ea7ded08f1ecc73ae32a` — runbook/held-run close-order conditional;
- `6198a698c2f0e1710d16d5d53d1b4c3a9b76533b` — Space publish-plan current-bytes retake;
- `cde411463520dd45a8439a7206fab8fe32dbaff2` — CI-observations held-run refusal root-cause repair;
- `2cc48ae3f09a1edb0a7fbc780c70f58a50d5b765` — strict-typecheck environment boundary;
- `8d83b1a27176bb9580aaf055db27b4680d68ed7c` — heavyweight replay scope provenance hardening;
- `5735a4084372486d70ed7bdc1edd1de237f91bec` — snapshot/owner-packet dependency fixed point;
- `62089724f7cd818f20bd65795ce06086c9477ea6` — hostile wave-25 verifier/integration audit.

The rejected head `efe43fe4304685f6fad659795772cae80b18ca44` is correctly **not** an ancestor. The rejection rationale is independently plausible: its pinned manifest object is present in the clone, and exactly seven pinned test files overlap the final integration's changed-test surface: `tests/test_close_automation.py`, `tests/test_close_chain.py`, `tests/test_close_integration_checklist.py`, `tests/test_close_verifier_adversarial_audit.py`, `tests/test_focused_pytest_command_manifest.py`, `tests/test_runbook_closeorder_conditional.py`, and `tests/test_w23_verifier_integration_audit.py`. That matches D329's composability rejection at `docs/DECISIONS.md:8791`.

No file under `src/`, `data/`, `results/`, `eval/`, `paper/`, or `README.md` changed in the integration range. In particular there is no diff for `docs/PRE-REGISTRATION.md`, `docs/PREREG-V2.md`, `docs/RUBRIC.md`, `data/membership/G200-*.json`, `docs/FROZEN.sha256`, `release/FROZEN-INPUTS.sha256`, or `data/labels/`.

## 3. Frozen inputs, privacy, secrets, publication and scientific framing

Independently reproduced gates:

- `make check-frozen` — **PASS**: 25 frozen files match `docs/FROZEN.sha256`; 21 frozen inputs match `release/FROZEN-INPUTS.sha256`;
- `make privacy-gate` — **PASS**, with the standing limitation that `docs/private/` is absent so content comparison had nothing to compare;
- `make secret-scan` — **PASS**: 1,118 tracked text files, no credential-shaped string;
- direct scan of all 11,641 added diff lines for GitHub/Hugging Face/AWS/private-key/token-shaped strings — **0 hits**;
- `make release-hygiene` — **PASS**;
- `docs/private/` is absent and no `docs/private` path is tracked.

Scientific framing is careful. D329 says the integration is post hoc accounting only, changes no registered input/record/section/lock, decides no owner/waiver/held/publication/deposit/tag/pull-request/arXiv/close question, and does not represent red evidence or fixed points as validation-green (`docs/DECISIONS.md:8787`). It also says none of the nine accepted lanes is a scientific result or close execution (`docs/DECISIONS.md:8789`). I found no contradictory scientific-surface change.

Generated-number discipline is good inside the repository:

- `scripts/check_stale_prose.py` — **PASS**;
- `scripts/check_prose_figures.py` — **PASS**: 133 pins, 22 table cells, 182 paper macros, 75 anchored phrases, and all 576 typed paper numbers accounted for;
- decision headings in `docs/DECISIONS.md` are exactly D001–D329: 329 unique, contiguous, no gaps or duplicates;
- recursive `def test_` count over `tests/**/test_*.py` is 3,079, matching `space/public/data/stats.json` `repo.n_tests`; `repo.n_decisions` is 329.

## 4. Positive checks independently reproduced

At exact HEAD `408fc4f6f8317791549c630a36b35492d2ce1251`, in the fresh verifier clone:

### Strongest offline artifact and typecheck checks

- `make check-deterministic` — **PASS**: 21 generators reproduce committed bytes byte-for-byte; h6 replay is bit-identical (150/150 holdout, 93/93 gold, 153/153 all-labels confidences, max abs diff 0.0); explicit not-run scope remains `h2-replay-S10k-U`, `h2-replay-S10k-S`, and `dinov2-reextraction`. The tree was clean afterwards.
- heavyweight environment probe — **PASS**: Python 3.11.18; all declared constraint modules present and version-matched, including torch 2.14.0, transformers 5.16.1, aiohttp 3.14.3, modal 1.5.5.
- `make typecheck` — **PASS**: `Success: no issues found in 411 source files`.

### Exact affected-surface pytest replication

The integrator's exact composition, recovered from harvested process text rather than from the report, is the 15 changed test files plus:

`tests/test_dinov2_tolerances.py`, `tests/test_dinov2_owner_decision.py`, `tests/test_owner_decision_dossier.py`, `tests/test_owner_publication_cascade.py`, `tests/test_ci_held_owner_packet.py`, `tests/test_export_space_data.py`, `tests/test_postdelete_execution_readiness.py`, `tests/test_heldrun_rehearsal_execution_readiness.py`, `tests/test_w24_verifier_integration_audit.py`.

My independent rerun produced exactly:

```text
23 failed, 551 passed in 207.98s
```

The failure positions in the 574-test progress stream are byte-for-byte the same positions as in the harvested integration log: 195, 196, 253, 254, 266, 330, 331, 334, 338, 339, 340, 439, 460, 468, 470, 472, 474–477, 479, 569, 570. This is strong reproduction of the integration's red result, not validation-green evidence.

Failure distribution:

- 2 registered-boundary/adversarial-audit failures: `tests/test_close_verifier_adversarial_audit.py:208` and `:241`;
- 3 stale history-waiver rehearsal failures: `tests/test_history_waiver_followup.py:367`, `:379`, `:603` (stored removal digest and scratch `D262` are stale; next free entry is D330);
- 3 wave-23 audit failures: `tests/test_w23_verifier_integration_audit.py:85`, `:110`, `:192` (registered-boundary retake and mechanical-pin debt visible);
- 3 wave-25 audit failures: `tests/test_w25_verifier_integration_audit.py:75`, `:97`, `:116` (strict-red horizon advanced; wave-25 report accretion now exists; close audit has B3 in addition to B2);
- 10 held-run owner-packet failures: `tests/test_ci_held_owner_packet.py:62`, `:242`, `:382`, `:418`, `:434`, `:462`, `:480`, `:511`, `:516`, `:556` (archive two waves behind; stored in-history rehearsal taken on other gate/tolerance bytes);
- 2 wave-24 audit failures: `tests/test_w24_verifier_integration_audit.py:95` and `:103` (`B3:registered-boundary-retake-incomplete` now visible; `retake_incomplete` true).

### Procedural fixed points that pass

All of these passed independently:

- `make check-ci-observations` — passes as a gate while intentionally ending NOT CLOSED for held run 46605091535;
- `make check-ci-runs-status` — record predates integration and handoff says so;
- `make check-heavyweight-environment-contract` — current;
- `make check-postdelete-negative-evidence` — current, negative evidence explicitly not a retake/close;
- `make check-postdelete-execution-readiness` — current, no rehearsal run;
- `make check-heldrun-rehearsal-readiness` — current, no rehearsal run;
- `make check-owner-decision-dossier` — current, NOT DECIDED;
- `make check-owner-publication-cascade` — current in dependency order;
- `make check-dinov2-owner-decision` — current, NOT DECIDED;
- `make check-focused-pytest-command-manifest` — current;
- `make check-replay-scope-provenance` — exclusions present, slow, digest-pinned and prose-carried;
- `make check-w25-verifier-integration-audit`, `scripts/w23_verifier_integration_audit.py --check`, `scripts/w24_verifier_integration_audit.py --check` — all current as generated fixed points;
- `scripts/close_verifier_adversarial_audit.py --check` — current with 2 open procedural items, no owner decision or close claim;
- `scripts/runbook_closeorder_conditional.py --check` — current, execution correctly not taken;
- `scripts/wave25run_48050750295_harvest.py --check` — run 48050750295 consistently red evidence, not validation;
- `scripts/close_chain.py check` — 25 phases, 17 records, 29 refused orders, each refused;
- `scripts/hf_publish.py --check` — pass;
- `make check-hf-plan-continuity` — pass;
- `scripts/check_registered_boundaries.py` — pass: 9 locked files, 8 registered sections, 14 post-hoc artifacts consistent.

Archive digest spot checks also pass byte-for-byte: the wave-24 pre-ledger zip, wave-25 integration report object, and wave-25 verifier report object each hash to their content-addressed filenames.

### Space build and publication-plan chain

After disk space recovered, a fresh `npm ci` (131 packages) and `npm run build` under node v24.22.2/npm 10.8.3 succeeded. Then:

- `make check-space-build` — **PASS**: 9 built files, each the bytes `docs/HF-PUBLISH-PLAN.json` names;
- `scripts/hf_publish.py --check` — **PASS**;
- `scripts/hf_plan_continuity.py --check` — **PASS**;
- `scripts/hf_plan_continuity.py --drift` — no tracked Space input moved since the plan; a retake would restate it; availability remains stale.

Nothing was uploaded or published by this verifier.

### Intentional negative fixed points reproduced

These failures match the integration's disclosed structural debt:

- `make check-evidence-archive` — refuses with exactly one finding: this is a wave-26 integration tree and wave 25 is open in `docs/archive/` because no finished run on the commit it is about is observed;
- `scripts/ci_held_owner_packet.py --check` — refuses with exactly two findings: archive two waves behind and stale in-history rehearsal inputs (`scripts/check_ci_observations.py`, `scripts/dinov2_observations.py`, `scripts/evidence_archive.py` changed);
- `STRICT=1 make check-ci-red-history` — refuses with exactly one horizon finding: 29 non-ledger commits follow the observation at `b50feef2a916`; no final-close-push observation was fabricated;
- `scripts/snapshot_freshness.py` — STALE: `docs/AVAILABILITY.json` was observed at `530cf1b012df`, HEAD is 183 commits past it, and `space/public/data/stats.json` moved; the publish plan itself is current-bytes but four commits old.

## 5. Wave-25 verifier numbered nonblocking findings: dispositions

The authoritative input was `/home/ubuntu/repos/hillclimb-notes/w25-reports/vernier-verifier.md`. Its numbered nonblocking findings are at lines 149–167 there.

- **N1, composed pytest batch unpinned** — intentionally preserved in substance, honestly bounded, and now recurring. Wave 26 does not invent the historical wave-25 410/377 commands; D328 pins forward reconstructions only and says the historical invocations remain unreconstructed (`docs/DECISIONS.md:8775`). The 410-manifest closure lane was rejected rather than falsified (`docs/DECISIONS.md:8791`). However the wave-26 integration report repeats the same class of defect for its own headline 574-test batch: it gives 23/551 but no exact file list or executable manifest. I could reproduce it only because the process display and `/tmp/changedtests` survived on the shared machine. This is honest but not closed.
- **N2, full strict typecheck environmentally unverified** — honestly repaired forward for the wave-26 head. D325 expressly scopes this as forward evidence rather than retroactive wave-25 cleanliness (`docs/DECISIONS.md:8711`). I independently ran the full target here: 411 source files, no issues. The immutable wave-25 head remains historically unretrovalidated, which the audit preserves; that is not a defect in this integration.
- **N3, h2/DINOv2 outside offline pass** — intentionally preserved and strengthened as provenance. The deterministic pass still excludes `h2-replay-S10k-U`, `h2-replay-S10k-S`, and `dinov2-reextraction`; D326 and `check-replay-scope-provenance` machine-pin that boundary (`docs/DECISIONS.md:8727`).
- **N4, first deterministic failure was verifier-environment noise** — not branch debt and not laundered. The wave-25 note was a usability/environment warning, not a gate failure at a correct environment. In this verification the first deterministic run in the fresh clone passed because the provisioned Python 3.11 environment was already complete. No gate semantics were changed.
- **N5, fixed points are not validation-green evidence** — intentionally preserved and honored. D329 repeats the boundary (`docs/DECISIONS.md:8787` and `:8799`), and the integration report's red posture section (`vernier-integration.md:160-188`) does the same.

For completeness, the older mirror/alternates environmental debt also remains environmental: this verifier clone has no alternates, but the local bare mirror `/home/ubuntu/repos/w26-shared-work/vernier.git` still lists only the wave-24 integrated ref among the recent integrated refs, not wave 25 or wave 26. `clone_mirror_provenance.py --check` correctly treats this as a per-ref environmental comparison rather than branch evidence.

## 6. Accepted checkpoints: real improvements?

| checkpoint | independent assessment |
|---|---|
| wave-25 exact hosted red-run harvest | **Real accounting repair.** Run 48050750295 is consistently ledgered/archived as red evidence: history success, space failure, validate failure. The fixed point passes and explicitly says not validation. |
| post-delete negative rehearsal | **Real evidence preservation, no close advance.** The byte-pinned wave-25-head rehearsal record and validate log exist; it is stale for current inputs and is not a retake of wave-26 content. It does not authorize close. |
| runbook/held-run close-order conditional | **Real blocker sharpening.** The fixed point passes with execution correctly not taken. |
| Space publish-plan retake | **Real repair.** Fresh build matches the plan byte-for-byte; `hf_publish --check` and continuity pass. Availability snapshot debt remains separate. |
| CI-observations refusal root-cause repair | **Real narrow repair.** The zero-byte duplicate collision is repaired; `check-ci-observations` passes as a gate while preserving the held-run NOT CLOSED refusal semantics. |
| strict typecheck environment boundary | **Real improvement.** Full strict typecheck is now independently verified at the integration head, and the dependency boundary is machine-readable. |
| heavyweight replay scope provenance | **Real hardening.** The offline pass's exclusions cannot silently disappear; validate now includes this fixed point (`Makefile:454`). |
| snapshot/owner-packet dependency fixed point | **Real dependency repair without greenwashing.** Owner dossier/cascade pass and remain NOT DECIDED; the held packet intentionally refuses. |
| hostile wave-25 verifier integration audit | **Real procedural improvement.** Verifier logs are preserved byte-for-byte, command-provenance boundaries are honest, red evidence is not laundered, and fixed points regenerate cleanly. Some audit tests remain red because the audit honestly sees advanced/incomplete debt. |

None of these is a scientific result, and none is represented as one. They are nonetheless real improvements in evidence accounting, environment truthfulness, reproducibility boundaries, and close-order visibility.

## 7. Integration-report claim audit

Accurate or independently supported:

- exact branch/base/head and pushed state;
- nine accepted heads ancestors; rejected 410 head not an ancestor;
- range and diff-surface accounting;
- frozen-input, privacy, secret, release-hygiene, prose-figure, stale-prose, workflow and registered-boundary gates;
- strict typecheck 411 files;
- deterministic gate 21 byte-identical generators plus bit-identical h6 replay, with explicit heavyweight exclusions;
- exact focused result 23 failed, 551 passed;
- Space build/publish-plan/continuity chain;
- owner/DINOv2 decisions remain NOT DECIDED;
- intentional evidence-archive, held-owner-packet, strict-red-history and snapshot/availability debt;
- no upload/publication/owner/close decision by the integration.

False or imprecise:

1. **`git diff --check` claim is false.** `vernier-integration.md:96` says it passed. At the pushed head it exits 2 with 36 trailing-whitespace findings: 28 in `docs/observations/waiver-rehearsal/postdelete-failed-b4f11d827b61-20261208T144302Z.validate.log`, 6 in the byte-archived wave-25 integration report object, and 2 in the byte-preserved wave-25 verifier deterministic logs. D328 openly declined to claim the blanket check because of byte-preserved whitespace (`docs/DECISIONS.md:8779`), so the final integration report regressed the lane's own precision.
2. **The 574-test composition is not pinned in the report or committed manifest.** The number is exactly reproducible, but only after harvesting machine-local process residue. This is a recurrence of wave-25 N1, not a hidden test failure.
3. The project's `integration_report_wording.py --lint-report` refuses the report for the phrase “sound integration” at `vernier-integration.md:155`: “vague positive branch characterization: soundness is not an executable validation state.” This is a wording-control failure outside `make validate`, not evidence about the branch itself.

## 8. Blocking findings

### B1 — no green exact-head validation exists, and the exact affected-surface suite is red

No green hosted validation of `408fc4f6f8317791549c630a36b35492d2ce1251` exists or is claimed. Independently, the exact affected-surface batch is red: 23 failed, 551 passed. Even though the failures are disclosed structural/procedural debt rather than concealed defects, `make validate` includes `test` (`Makefile:454`) and cannot be green while these committed tests fail. This alone prevents ready.

### B2 — close execution remains stopped, with archive/rehearsal/ledger/snapshot debt

The close chain remains correctly stopped before post-delete rehearsal. Wave 25 is open in the evidence archive; the held-run in-history rehearsal is stale; `ci-held-owner-packet` refuses on archive lag and rehearsal inputs; strict red-history horizon stops 29 non-ledger commits behind HEAD; the availability snapshot is stale; and owner/waiver/held/publication remain NOT DECIDED. D329 says this at `docs/DECISIONS.md:8797`; my fixed-point runs reproduce it. This is honest debt, but not close readiness.

## 9. Nonblocking findings

### N1 — final report falsely claims a clean `git diff --check`

As detailed above, the check fails only on byte-preserved evidence whitespace. The whitespace itself is intentional and should not be cleaned by rewriting evidence; the report sentence is nevertheless false and must be corrected or scoped in successor reporting.

### N2 — the wave-26 focused batch is reproducible but not machine-pinned

The exact composition exists only in volatile machine residue, not in the integration report or committed focused-command manifest. Future integrations should pin the final affected-surface command before running it, especially when the result is red and load-bearing.

### N3 — Space dependency audit noise remains visible

Fresh `npm ci` reports 4 vulnerabilities (3 high, 1 critical) in the Space dependency tree. This did not originate in the integration diff and is not part of the project's validation gate, but it is reproducible build-output noise and should not be silently treated as clean supply-chain evidence.

### N4 — local mirror hygiene remains environmental debt

The verifier clone is self-contained and has no alternates. The shared local bare mirror remains behind current integrated refs. This does not impeach the GitHub branch or the fresh clone, but the environmental debt noted by prior verifiers is not closed.

### N5 — full broad validation remains intentionally unrun

Neither integration nor this verifier ran the full multi-thousand-test `make validate` from scratch at the final head. The exact affected-surface red result already prevents a green reading, so this is not missing positive evidence; it is a scope boundary. Any future close push still needs lawful full validation after the ordered rehearsals and snapshot retakes.

## 10. Bottom line

This is not a reject case. The integration is byte-honest in its central composition and evidence accounting: it preserves red evidence as red, repairs real procedural defects, introduces no scientific-surface or frozen-input change, passes the strongest deterministic artifact gate, passes full strict typecheck, reproduces the Space build exactly, and keeps owner/publication/close questions undecided. The nine accepted checkpoints are real procedural improvements. The rejection of the non-composable 410-command lane is justified.

It is also not ready. The exact affected-surface test batch is red in the same way the integration reports; the structural close-order debt is real and reproduced; no green exact-head validation exists; and close execution remains stopped. The correct disposition is **needs-fix** — with the caveat that the principal fixes are downstream close-order/scientific-validation work, plus correction of the false diff-check sentence and pinning of future focused-test commands, not rejection of the integration as dishonest.
