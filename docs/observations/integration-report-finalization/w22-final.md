# Wave-22 vernier integration report (machine-final strict-red-count correction; not a close)

Integration branch: `hillclimb/w22-integrated-vernier`
Base: `hillclimb/w21-integrated-vernier` at `57f460fb3a802855eb807810be62fdbbe6125ee1`
Final evidence head: `186e405d145f3f3b142ad2335094414f607b0d23`

This report is machine-final only in the narrow sense that the draft's strict-red count sentence is superseded by a machine recount at the pinned final evidence head. It is not a validation-success verdict, a close report, a red-ledger completion report, a repair of the wave-21 audit provenance defect, an owner decision, or a publication decision.

## Exact hosted-run evidence

At the hosted-run API observation recorded at 2026-12-07T06:09:14Z (read-only GitHub Actions run API GET), run 47742503708 attempt 1 on head `186e405d145f3f3b142ad2335094414f607b0d23` was status `completed` with conclusion `failure`. Its creation time was 2026-12-07T03:27:23Z; the creation time is not the observation time. The executable green gate admits only status `completed` with conclusion `success`; any other conclusion is not green, and even that exact pair is not by itself a close or owner decision.

The exact wave-22 final-head run is completed with conclusion `failure`. The executable green gate therefore does not admit it. This correction does not infer job-log test counts from the run object.

## Strict-red count correction

The preserved draft contains the pre-final-commit count:

> - `python3 scripts/ci_red_history.py --check --strict` exits 1. The strict ledger horizon is still the wave-21 observation at `451b270679a9`; 20 commits after it are more than run-record changes, and the run record does not yet name `hillclimb/w22-integrated-vernier`. This is expected close-order debt, not a reason to rewrite history.

The authoritative verifier input corrects it:

> 2. The strict-red paragraph says 20 commits follow the ledger horizon (`vernier-integration.md:141`). At the final head the strict checker and `git rev-list` both count **21**. This appears to be a pre-final-commit count not retaken after the reconciliation commit. It is minor compared with B2 but should be corrected.

This control independently recomputed the range `451b270679a963d6c0100c4b0c9f553d322c51a0..186e405d145f3f3b142ad2335094414f607b0d23` with git. The machine-readable artifact `docs/observations/integration-report-finalization/w22-strict-red-count.json` has sha256 `f5161d20ca8868ef71b8a80945a624c180a3a6ad2fc54cfd7452167ed29b50da` and lists every commit hash in that range. Its count is the length of that list: 21 commits, of which 7 are merge commits. The number in this paragraph is rendered from that artifact computation, not transcribed.

For the wave-22 final evidence head and the ledger state described by the draft, the corrected bullet is:

- `python3 scripts/ci_red_history.py --check --strict` exits 1. The strict ledger horizon is still the wave-21 observation at `451b270679a9`; 21 commits after it are more than run-record changes, and the run record does not yet name `hillclimb/w22-integrated-vernier`. This is expected close-order debt, not a reason to rewrite history.

This is a historical correction about the pinned final evidence head. If a later lawful close-order phase retakes the ledger horizon, that later state needs its own exact-head recount. The reusable machinery for that recount is `scripts/strict_red_recount.py`, which requires the full horizon and full exact report head rather than reading the worktree's current HEAD; this artifact neither predicts nor blocks that later recount.

## Adjacent report defect explicitly not repaired here

The draft's focused-test and wave-21-audit currency claims are not carried forward as clone-independent truth. The authoritative verifier input says:

> 1. The claimed 80-test focused batch did not pass here: it is 79 passed, 1 failed because of B2. Consequently the claims that `w21_integration_audit --check` is current (`vernier-integration.md:100-105`) and that both wave-integration audits are current in D300 (`docs/DECISIONS.md:8300`) are clone-provenance contingent and false in a normal full clone.

This lane corrects the strict-red count only. It does not repair or hide the clone-object-dependent wave-21 audit artifact; that remains a separate blocking repair. Because that defect is known, no machine-final endorsement of the draft's 80-test batch claim is made here.

## Non-claims

No red run is greenwashed. No full post-delete rehearsal success, runbook rehearsal, owner package retake, publication snapshot, owner dossier final currency, privacy absence, paper stamp, strict red-ledger continuation, close record, owner decision, waiver decision, held-run disposition, tag, deposit, upload, pull request or arXiv action is claimed here.

## Source and mutation boundary

The immutable draft input is `docs/observations/integration-report-finalization/w22-draft-source.md` with sha256 `dfe8deb1a35fe11464109a294f029aca33bdef639daf28f9462421f122ed9f41`. The authoritative verifier input is `docs/observations/integration-report-finalization/w22-verifier-input.md` with sha256 `0a8050b16b4b601a90fed7bd864f6f4c077eb6ff7492082054953b9e8c8f7428`. The outside reports are not edited. A change to either pinned input, the exact hosted-run record, the committed red-ledger evidence for the pinned horizon, the git history in the pinned recount range, or this renderer makes `--check-final` fail until the finalization is regenerated and reviewed in a new commit.
