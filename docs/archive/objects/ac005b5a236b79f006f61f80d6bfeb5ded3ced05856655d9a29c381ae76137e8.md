# vernier wave-27 integration — independent verification

**Verdict: `needs-fix`, not rejection.**

The finisher's central claims reproduce. In a separate VM, on a fresh clone at the exact pushed head, a complete `make -k validate` is **completed red** with the same 11 failing tests and every other prerequisite passing. The integration is frozen-clean, secret/privacy-clean and honestly framed. It is not ready: exact-head validation is red locally and hosted, and close remains stopped on three unrun rehearsals.

- Repository: `caiotheodoro/vernier`
- Base: `hillclimb/w26-integrated-vernier` = `408fc4f6f8317791549c630a36b35492d2ce1251`
- Verified commit: `54411056f3d97a80a4700c48d12c40d547fd1dc1`
- `git ls-remote` at start and end of verification: `hillclimb/w27-integrated-vernier` is still exactly this commit; the branch did not advance.
- This verifier made no edit, commit, push, PR, upload or arXiv action. Both verifier clones end with a clean `git status`.

## 1. Method and environment

- Fresh full clone from the GitHub proxy (not a worktree, no alternates, not shallow), branch checked out by name at `5441105`. A second local clone at the same commit was used for the fixed-point gates so they did not run inside the tree under validation.
- Fresh venv: Python 3.11.18, `pip install -e ".[dev,data,stats,probes,judges,cloud]" -c constraints.txt` (torch 2.14.0, transformers 5.16.1) — the same resolved versions the finisher names.
- Node v24.11.1 for the Space build (the finisher used v24.23.0).
- No finisher log was available to me and none was used. The finisher's run at the inherited head `3dbcba3` was **not rerun**; its 16-failure result is unverified by me.
- Verifier logs are machine-local under `/home/ubuntu/repos/w27-verify-logs/` and are not committed or archived.

## 2. Branch, base, diff, checkpoints

| item | finisher | verifier |
|---|---|---|
| base is ancestor of head | yes | yes |
| commits in `408fc4f..5441105` | 45 (40 + 5) | 45, of which 10 merges |
| diff | 121 files, +13,981 / −5,889 | identical |
| `hillclimb/w27/*` lane heads on remote | 10, all merged | 10, each an ancestor of `5441105` |
| five repair commits | `60caae8`, `aec8ca3`, `10ed6f4`, `c955a9b`, `5441105` | present, linear on top of `3dbcba3`, file lists as described |

Diff surface: 46 added, 75 modified, none deleted or renamed. Everything is under `docs/`, `scripts/` (13 files), `tests/` (17 files), plus `space/public/data/stats.json` (only `n_decisions` 329→338 and `n_tests` 3079→3119).

## 3. Frozen-file compliance

Empty diff against the base, and no commit in the range touches, any of: `docs/PRE-REGISTRATION.md`, `docs/PREREG-V2.md`, `docs/PREREG-V2.md.sha256`, `docs/RUBRIC.md`, `docs/FROZEN.sha256`, `release/FROZEN-INPUTS.sha256`, `data/` (so `data/membership/G200-*.json` and `data/labels/`), `src/`, `results/`, `eval/`, `paper/`, `README.md`, `AGENTS.md`, `CONTRACTS.md`, `pyproject.toml`, `constraints.txt`, `Makefile`, `.github/`.

`make check-frozen`: 25 frozen files match `docs/FROZEN.sha256`; 21 files equal `release/FROZEN-INPUTS.sha256`. `make check-registered-boundaries`: 9 locked files, 8 registered sections, 14 post-hoc artifacts consistent.

## 4. Secrets and private data

- `make secret-scan`: 1,164 tracked text files, 11 rules, nothing found. My own pattern grep over the added lines of the range (HF, GitHub, `sk-`, private-key shapes) found nothing.
- `make privacy-gate`: passes. `docs/private/` is ignored, untracked, absent from every ref's history here. As the finisher says, the content-leak comparison had nothing to compare because the directory is absent.
- `make release-hygiene`: pass.
- Hygiene note (see N3): added evidence files carry machine-local paths (`/home/ubuntu/repos/w26-shared-work/...`, `/home/ubuntu/.devin-files/...`). No credential or personal data; the only e-mail-shaped string added is `lane@example.invalid`.

## 5. Validation: independent complete run at the exact head

`make -k validate` on the clean fresh clone at `5441105`, run to completion, not interrupted.

**Classification: completed red (rc=2). Not interrupted, not green.**

| prerequisite | finisher | verifier |
|---|---|---|
| `test` | 11 failed / 4232 passed / 7 skipped | **11 failed / 4231 passed / 8 skipped** (2120.78s) |
| failing tests | 7 + 2 + 2 | same 11 test ids (below) |
| `typecheck` | Success, 414 files | Success, 414 files |
| `check-deterministic` | 21 generators byte-identical, h6 replay within tolerance | same; h6 replay bit-identical (max abs diff 0); not run: `h2-replay-S10k-U`, `h2-replay-S10k-S`, `dinov2-reextraction` |
| `check-reproduction` | 20 offline steps byte for byte | same |
| `check-r2-rehearsal` | record reproduced, 3 open conflicts | same (31 steps, 28 as documented, 3 open) |
| every other prerequisite | pass | pass; the only `make: ***` line in the log is `test` |

The one-test difference is explained and is not a discrepancy: `tests/test_hf_rebuild_package.py` skips one test when `space/dist` is not built, and my validate clone had no Space build at that point. After `make space` in that clone the file runs 15 passed, 0 skipped, which gives the finisher's 4232 / 7.

The 11 failures:

- `tests/test_ci_held_owner_packet.py` — 7 tests. Cause reproduced by `make check-ci-held-owner-packet`: the stored in-history rehearsal was taken in clones of `76ac63611472` on other bytes of `scripts/check_ci_observations.py`, `scripts/dinov2_observations.py`, `scripts/evidence_archive.py`.
- `tests/test_history_waiver_followup.py` — 2 tests. `make waiver-rehearsal-order`: `make validate` was not part of the post-delete run; it appended D331 and the next free entry is D339.
- `tests/test_history_waiver_owner.py` — 2 tests. The removal edit changed since the runbook was rehearsed.

I agree with the finisher's reading that these are rehearsal-record debt that no generator can repair; I did not run the rehearsals either.

## 6. Hosted runs (read from the GitHub API, not from the report)

All six runs on the branch are `completed` / `failure`, on the commits the finisher names: `48166029270` (`3dbcba3`), `48188522675` (`60caae8`), `48188625459` (`aec8ca3`), `48188663523` (`10ed6f4`), `48188719762` (`c955a9b`), `48188975746` (`5441105`). For the exact-head run the jobs are `validate` failure (step `make validate`), `history` success, `space` success. These are the only six runs listed for the branch. No green exact-head hosted run exists.

`STRICT=1 make check-ci-red-history` refuses with one horizon finding (74 non-record commits after the observation at `b50feef2a916`), so these six runs are indeed not ledgered.

## 7. Fixed points outside `make validate`

Pass (rc=0) at `5441105`: `check-ci-workflow`, `check-ci-observations` (run 46605091535 still held, NOT CLOSED), `check-ci-runs-status`, `check-evidence-archive`, `check-focused-pytest-command-manifest`, `check-replay-scope-provenance`, `check-stale-prose`, `check-prose-figures` (133 pins, 22 table cells, 182 paper macros, 75 anchored phrases, 576 typed numbers accounted for), `check-release-metadata`, `check-hf-publish`, `check-hf-plan-continuity`, `check-owner-publication-cascade`, `check-owner-decision-dossier` (NOT DECIDED), `check-dinov2-owner-decision` (NOT DECIDED), `check-postdelete-execution-readiness`, `check-heldrun-rehearsal-readiness`, `check-postdelete-negative-evidence`, `check-close-chain` (25 phases, 17 records, 29 refused orders), `check-w25-verifier-integration-audit`, `check-postrepair-snapshot-rehearsal`, the wave-23/24/26 audit `--check`, `close_verifier_adversarial_audit.py --check` (1 open procedural item), `runbook_closeorder_conditional.py --check` (execution not taken), `snapshot_freshness.py` (every hashed file unchanged since each snapshot), `hf_plan_continuity.py --drift` (nothing moved the Space since the plan).

Space: fresh `npm ci && npm run build`, then `make check-space-build`: 9 built files, each the bytes `docs/HF-PUBLISH-PLAN.json` names.

Refuse, as the finisher reports: `check-ci-held-owner-packet` (1 finding, stale in-history rehearsal; archive 1 wave behind), `STRICT=1 check-ci-red-history`, `waiver-rehearsal-order`, `waiver-chain-status` (owes followup rehearsal, runbook rehearsal, then `make paper-tables`).

Not checked by me: `waiver-rehearsal-preflight`, and the finisher's `integration_report_wording.py --lint-report` result (I did not have the report as a file).

## 8. Generated-number discipline and scientific framing

- No scientific surface changed (section 3), and `check-prose-figures`, `check-stale-prose`, `check-deterministic` and `check-reproduction` pass, so no prose number or generated artifact drifted from its source.
- D330–D338 each state post hoc procedural accounting only, that no red run, negative rehearsal or fixed point is validation-green evidence, and that owner, waiver, held-run, publication, deposit, tag, PR, arXiv and close are NOT DECIDED. A grep of added lines in `docs/DECISIONS.md` and `docs/HANDOFF.md` found no readiness or green-validation claim.
- `scripts/check_registered_boundaries.py` widens the admitted boolean vocabulary by three keys (`cascade_ok`, `source_all_ok`, `source_validate_ran`). D336 and D338 disclose this as observed provenance booleans for the followup record; the gate passes and no registered record or section changed.
- Red evidence handling: the worker-base post-delete rehearsal is committed as a failed record (`postdelete-failed-408fc4f6f831-...`), and waves 25/26 are closed in the archive as records with their runs still failure.

## 9. Finisher-report claim audit

Independently confirmed: head, base, ancestry, range numbers, lane merges, frozen and surface diff claims, the complete red validation at `5441105` and its failure list, typecheck, deterministic, reproduction, frozen, secret, privacy, release-metadata, hf-publish, space-build, plan-continuity, all listed fixed points, both intended refusals, all six hosted run conclusions, and `git diff --check` clean over the five repair commits.

Imprecise:

1. **`git diff --check` scope wording.** The report says whole-range findings are "only in byte-preserved evidence logs". Whole-range it exits 2 with 153 findings in 11 files; 10 are preserved logs, archive objects or the archived wave-26 report, but 3 findings are in `docs/WAIVER-OWNER-D149-D211.md` (lines 90, 92, 94), a page rendered by `scripts/waiver_owner_decision_package.py`, not a preserved log. The trailing double spaces are Markdown line breaks emitted by the generator and are pinned by its test, so this is not a defect to hand-edit, but the sentence is wrong in letter. This is the same class of wording slip as wave-26 N1, much reduced.

Unverified by me: the `3dbcba3` validation (16 failed / 4226 passed / 8 skipped and two failing gates), the finisher's log digests, the preflight NO-GO, and the report-lint result.

## 10. Blocking findings

- **B1 — exact-head validation is completed red, locally (twice, independently) and hosted.** 11 tests fail in `make validate`; run `48188975746` is failure. No green exact-head validation exists.
- **B2 — close remains stopped on unrun rehearsals and an unledgered tail.** `make waiver-followup-rehearse`, `make waiver-runbook-rehearse` and `ci_held_owner_packet.py --rehearse-in-history` were not run; the six red runs on this branch are not in the red ledger or archive; wave 27 is not yet closed in `docs/archive/`; `paper-stamp` retake is due.

## 11. Nonblocking findings

- **N1** — the diff-check wording slip in section 9.
- **N2** — commit `60caae8` turns a fixed pin in `tests/test_w24_verifier_integration_audit.py` into an agreement check against `docs/HANDOFF.md`. It is correct for both tree shapes, but it no longer pins which state an integrated tree must be in, and no `docs/DECISIONS.md` entry records the change (the finisher discloses this).
- **N3** — committed evidence carries machine-local absolute paths; harmless, but they are citations to files that no longer exist anywhere.
- **N4** — fresh `npm ci` still reports 4 vulnerabilities (3 high, 1 critical) in the Space dependency tree; unchanged from wave 26, outside the validation gate.
- **N5** — not run by finisher or verifier: `SLOW=1` deterministic half, h2 replays, DINOv2 re-extraction, mutation suites, multi-clone reproduction.
- **N6** — validation logs of both finisher and verifier are machine-local only.

## 12. Wave-26 verifier findings: disposition

- B1 (no green exact-head validation): open; now measured in full rather than on a 574-test batch, 23 → 11 failures.
- B2 (close stopped): partly reduced; archive lag for waves 25/26, availability snapshot and publish plan are current; rehearsals and strict ledger remain open.
- N1 (false diff-check claim): largely fixed; residual slip above.
- N2 (unpinned batch): closed for this wave; the whole suite was run and D331 pins the wave-26 batch.
- N5 (full validation unrun): closed; two complete independent runs at `5441105`, both red.

## 13. Bottom line

The wave-27 integration is an honest, real checkpoint: the composition is what the finisher says, nothing frozen or scientific moved, and its red result is reported as red and reproduces exactly. It is `needs-fix` because validation at the exact head is red and close is stopped. The next lawful steps are the three rehearsals in their stated order, then ledgering and archiving the branch's red runs and the wave-27 reports, then a fresh exact-head validation.
