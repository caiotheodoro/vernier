# vernier -- targets are the table of contents. `sample`, `human-labels`, `prompt-sweep`,
# `agreement`, `distil`, `card`, `test`, `typecheck`, `fixtures` and `validate` are real and run
# real code against real, collected data (docs/HANDOFF.md). `effective-n`, `survey`, `replicate`,
# `judge`, `domain-bias`, and `probe` are not wired to a target yet; they fail loudly (not
# silently) until the wave that implements them replaces the recipe -- see docs/HANDOFF.md.
# (There is deliberately no `estimate` target: PPI prevalence already runs, folded into
# `agreement` -- see that target's recipe. `docs/DECISIONS.md` D064 removed the standalone
# stub, since its own help text promised a design-effect column this repo's non-clustered PPI
# path (D039) cannot structurally supply, not just an unwired one.)
.PHONY: help effective-n survey sample replicate judge human-labels agreement prompt-sweep check-stale-prose check-judge-wording hf-dataset hf-model space space-data space-stats space-thumbs lock \
        domain-bias distil calibrate probe card validate validate-log privacy-gate \
        test typecheck fixtures check-eval-parquets check-label-rules check-prose-figures margin paper paper-tables install-hooks paper-source \
        cluster-posthoc inter-rater-v2 uncertainty \
        r2-audit coverage-accounting coverage-probe release release-verify check-frozen secret-scan release-hygiene check-deterministic freeze-dinov2-features ci-provenance integration-report-wording integration-composition-report clone-mirror-provenance net-overcall h6-diagnostics check-reproduction setup availability check-release-metadata r2-verify-inputs r2-preflight r2-audit-export check-ci-workflow check-ci-observations check-ci-observations-admit-held ci-runs ci-runs-all ci-runs-status check-ci-runs-status check-paper-stamp paper-rc check-paper-rc ppi-coverage h6-all-labels hf-plan hf-publish check-hf-publish coverage-caveat check-coverage-caveat check-registered-boundaries h2-replay r2-rehearsal check-r2-rehearsal waiver-cleanup-check waiver-cleanup-observe waiver-removal hf-package hf-package-verify hf-load-check snapshot-status ppi-coverage-profile hf-package-offline check-space-build waiver-followup-check waiver-followup-clone waiver-followup-github waiver-followup-rehearse paper-rc-status check-paper-rc-status rater-review-sensitivity hf-publish-dry-run hf-load-verify hf-ready hf-publish-package paper-rc-read posthoc-companion check-posthoc-companion check-evidence-archive evidence-archive-index evidence-archive-wave evidence-archive-pending evidence-archive-close evidence-archive-status evidence-archive-cite check-branch-reconcile ppi-coverage-surface ppi-surface-kernel-experiment waiver-owner-preflight waiver-owner-postdelete waiver-runbook-rehearse waiver-owner-check waiver-rehearsal-order waiver-chain-status waiver-chain-run waiver-chain-narrow waiver-rule-decision check-waiver-rule-decision waiver-rehearsal-preflight waiver-rehearsal-plan waiver-equality-rule-analysis check-waiver-equality-rule-analysis waiver-fourth-file-probe registered-boundary-fuzz check-registered-boundary-fuzz registered-boundary-fuzz-baseline registered-boundary-fuzz-rules-1-22 ppi-surface-independence-audit ppi-surface-drift-reconstruction ci-record-close check-ci-record-close ci-record-close-plan dinov2-owner-decision check-dinov2-owner-decision deff-jackknife-coverage paper-read-coverage check-paper-read-coverage registered-boundary-survivors check-registered-boundary-survivors hf-plan-continuity check-hf-plan-continuity hf-plan-drift hf-operator-sheet hf-operator-preflight hf-rollback-snapshot hf-rollback-verify hf-rollback-dry-run paper-read-debt check-paper-read-debt paper-rc-reconcile check-paper-rc-reconcile registered-boundary-adoption check-registered-boundary-adoption registered-boundary-adoption-provenance check-registered-boundary-adoption-provenance deff-interval-calibration hf-failure-rehearsal waiver-rehearsal-baseline paper-read-accounts check-paper-read-accounts paper-person-read-owner-packet check-paper-person-read-owner-packet check-deff-interval-freshness check-deff-interval-full waiver-owner-d149-d211 check-waiver-owner-d149-d211 owner-decision-dossier check-owner-decision-dossier r2-execution-readiness check-r2-execution-readiness postdelete-execution-readiness check-postdelete-execution-readiness heldrun-rehearsal-readiness check-heldrun-rehearsal-readiness postdelete-negative-evidence check-postdelete-negative-evidence heavyweight-environment-contract check-heavyweight-environment-contract heavyweight-environment-preflight waiver-interruption-evidence check-waiver-interruption-evidence w21-waiver-interruption-evidence check-w21-waiver-interruption-evidence owner-publication-cascade-plan owner-publication-cascade check-owner-publication-cascade owner-publication-cascade-rootcause integration-report-finalization postrepair-snapshot-rehearsal check-postrepair-snapshot-rehearsal focused-pytest-command-manifest check-focused-pytest-command-manifest replay-scope-provenance check-replay-scope-provenance

NOT_YET = @echo "not yet implemented -- see docs/HANDOFF.md for which wave lands this" >&2 && exit 1
PASS ?= primary
R1 ?= caio
PYTHON311 ?= python3.11
# The committed data/rung1_distillation.json used the first 93 primary labels (D061, D105).
# `make distil DISTIL_ARGS=` would run on every label held today instead: a different, post-hoc
# run. Since D121 the script refuses to write it over the registered record; give it another
# file with `DISTIL_ARGS="--out <file>"`.
DISTIL_ARGS ?= --first-n-gold 93

help:
	@grep -E '^[a-z0-9-]+:.*?## .*$$' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

effective-n:   ## H8: participant-count precision disparity per corpus (not ICC-adjusted effective N, D031). No experiment.
	$(NOT_YET)
survey:        ## docs/SURVEY.md -- novelty gate. Nothing downstream runs until this passes.
	$(NOT_YET)
sample:        ## Draw every sample in docs/PRE-REGISTRATION.md's dependency order and persist it.
	python3 scripts/draw_all_samples.py
# replicate/judge predate docs/DECISIONS.md D042's reframe (gemini-2.5-flash is deprecated;
# the panel is now the self-hosted Qwen3-VL judge alone) -- scripts/e2_replication.py is the
# real post-reframe equivalent (a comparison against Build AI's own published labels, not a
# replication) but doesn't share these targets' pre-reframe description, so it is run directly
# rather than wired here. Requires QWEN3VL_BASE_URL pointed at a live deployment.
replicate:     ## Reproduce Build AI's own protocol: 10k frames, gemini-2.5-flash, their prompt.
	$(NOT_YET)
judge:         ## Run the full judge panel over the sample.
	$(NOT_YET)
human-labels:  ## Collect human gold against docs/RUBRIC.md. Never automated. Usage: make human-labels RATER=caio [PASS=primary|retest]
ifndef RATER
	$(error RATER is required, e.g. make human-labels RATER=caio)
endif
	python3 scripts/human_labels_cli.py --rater "$(RATER)" --pass "$(PASS)"
agreement:     ## Judge-vs-human agreement (AC1/kappa, bootstrap CI), H4/H5, PPI prevalence, H7 calibration.
	python3 scripts/wave4_analysis.py
prompt-sweep:  ## Prompt-sensitivity sweep (H3) over E10k-ego. Requires QWEN3VL_BASE_URL live.
	python3 scripts/e5_prompt_sweep.py
domain-bias:   ## The decisive experiment: same panel, matched Ego4D / EPIC-KITCHENS samples.
	$(NOT_YET)
distil:        ## Train the rung-1 open instrument (DINOv2 features + linear probe) and calibrate its abstention cascade (D061).
	python3 scripts/distill_rung1.py $(DISTIL_ARGS)
calibrate:     ## Folded into `make distil`: AbstentionCascade.calibrate_threshold runs there, not as a separate step.
	@echo "calibration is not a separate step -- scripts/distill_rung1.py calls AbstentionCascade.calibrate_threshold as part of 'make distil'. Run that instead." >&2
probe:         ## Result 2: transfer probe. Kill-gated -- see docs/METHOD.md.
	$(NOT_YET)
card:          ## Emit the measurement card, including "what could not be checked".
	python3 scripts/emit_card.py

space-thumbs:  ## Build the Space's thumbnail atlas from the cached eval parquet (D073). Rarely.
	python3 scripts/export_space_thumbnails.py

space-data:    ## Build the Space's precomputed JSON (space/public/data/) from committed data/.
	python3 scripts/export_space_data.py

space-stats:   ## Rebuild space/public/data/stats.json alone from the committed frames.json (no parquet scan). Run after the last decision entry and test of a session (D102).
	python3 scripts/export_space_data.py --stats-only

space:         ## Build the static Space into space/dist/ (needs node; run space-data first).
	cd space && npm ci && npm run build

test:          ## Wave 0: run the pytest suite (contract records + fixture generator).
	python3 -m pytest

typecheck:     ## Wave 0: mypy --strict over src/vernier, tests, scripts and cloud.
	python3 -m mypy src/vernier tests scripts cloud

lock:          ## Re-resolve constraints.txt (universal, py3.11) -- a deliberate dependency bump, never a side effect. Verify with `make validate` after.
	uv pip compile pyproject.toml --all-extras --universal --python-version 3.11 -o constraints.txt

fixtures:      ## Wave 0: regenerate tests/fixtures/{valid,malformed}/*.json from tests/fixtures.py.
	python3 scripts/generate_fixtures.py

check-eval-parquets:  ## D016: verify evaluation parquets contain the frames the published labels refer to.
	python3 scripts/check_eval_parquets.py

check-corpus-manifest:  ## D071: reconcile the raw-corpus clip manifest against the published 2,153-worker/85-factory figures.
	python3 scripts/check_corpus_manifest.py

paper-tables:  ## Regenerate the paper's LaTeX tables from the committed result files (D086)
	python3 scripts/export_paper_tables.py

paper: paper-tables  ## Build paper/vernier.pdf with tectonic (not part of validate; needs tectonic)
	cd paper && SOURCE_DATE_EPOCH=1795996800 tectonic -X compile --keep-logs vernier.tex  # fixed epoch (2026-11-30 00:00 UTC, the \date): the PDF is byte-reproducible from a given source. --keep-logs leaves vernier.log for the overfull-box test (D100)

paper-source:  ## Package paper/ as a standalone TeX source archive under paper/dist/ and compile it outside the repository (D112; needs tectonic). Uploads nothing.
	python3 scripts/build_paper_source.py

paper-rc: paper-source  ## Read the PDF `make paper-source` built at HEAD page by page (stamps, page references, printed digests, fonts, metadata) and write docs/PAPER-RC.{json,md} and the status block in docs/HANDOFF.md (D118, D139, D146; needs tectonic and poppler). READ=Dnnn names the decision entry that records a read of the pages; whether a program or a person read them is in docs/PAPER-READ-COVERAGE.md, and naming an entry is not a person's read. PREV=path is the previous candidate's PDF, needed only when the committed record carries no page text digests to compare with. Tags, deposits and uploads nothing.
	python3 scripts/paper_release_candidate.py $(if $(READ),--read-entry $(READ)) $(if $(PREV),--previous-pdf $(PREV))

paper-rc-read:  ## Offline (D146): READ=Dnnn repoints docs/PAPER-RC.{json,md} at the entry that holds the read of its pages, after a merge renumbered it. Refused unless that entry names the candidate commit.
	python3 scripts/paper_release_candidate.py --set-read-entry $(READ)

paper-rc-status:  ## Offline (D139): write into docs/HANDOFF.md whether docs/PAPER-RC.md still describes the paper at HEAD, and which files moved if not. Run after a paper edit that does not rebuild the candidate.
	python3 scripts/paper_release_candidate.py --status

check-paper-rc-status:  ## Offline, in validate (D139, D146): docs/HANDOFF.md says of the candidate record what is true of it at HEAD, current or stale, and the entry the record names as the read of its pages names the candidate commit. A stale record passes; a handoff that does not call it stale fails.
	python3 scripts/paper_release_candidate.py --check-status

check-paper-rc:  ## Offline (D118, D146): docs/PAPER-RC.md is the rendering of its .json, and the paper sources, the card, CITATION.cff and .zenodo.json at HEAD are still the candidate's, the build stamp aside. Not in validate: a paper edit fails it until the candidate is rebuilt.
	python3 scripts/paper_release_candidate.py --check

paper-read-coverage:  ## (D183) Write docs/PAPER-READ-COVERAGE.{json,md}: which page of the candidate has been read at reading size by which read and by what kind of reader, and which listed defects a program can decide. PDF=path measures the candidate's PDF (refused unless its SHA-256 is the record's; needs poppler); without PDF it rerenders offline from the ledger and the stored measurements.
	python3 scripts/paper_read_coverage.py $(if $(PDF),--measure $(PDF),--render)

check-paper-read-coverage:  ## Offline (D183): docs/PAPER-READ-COVERAGE.{json,md} are what docs/PAPER-READ-LEDGER.json, the candidate record and the tree give, and the ledger claims no person's read without an attestation. In validate through `make check-paper-read-accounts` (D217), and in `make test` (tests/test_paper_read_coverage.py).
	python3 scripts/paper_read_coverage.py --check

paper-read-debt:  ## (D195) Write docs/PAPER-READ-DEBT.{json,md}: of the paper in the tree (not the candidate record), which pages a program has read and which a person has not, by page text digest against the ledger. MEASURE=1 reads the PDF `make paper-source` built (needs poppler; refused if that build is not of the tree's paper); DRAW=dir draws the pages no program has read (PAGES=6-9 for others) for a read; without either it rerenders offline. Builds, tags and uploads nothing.
	python3 scripts/paper_read_debt.py $(if $(DRAW),--draw $(DRAW) $(if $(PAGES),--pages $(PAGES)),$(if $(MEASURE),--measure,--render))

check-paper-read-debt:  ## Offline (D195): docs/PAPER-READ-DEBT.{json,md} are what the ledger, the candidate record and the tree give, and say so when the paper has changed since they were measured. In validate through `make check-paper-read-accounts` (D217), and in `make test` (tests/test_paper_read_debt.py).
	python3 scripts/paper_read_debt.py --check

paper-rc-reconcile:  ## Offline (D202): write docs/PAPER-RC-RECONCILE.{json,md}: the candidate record, the two page accounts and the ledger compared from committed files, a program's reads and a person's in separate columns, and which pages of a record rebuilt now would have no read behind them. Reads no PDF; builds, tags and uploads nothing.
	python3 scripts/paper_rc_reconcile.py

check-paper-rc-reconcile:  ## Offline (D202): docs/PAPER-RC-RECONCILE.{json,md} are what the committed records give, the records do not disagree, and with no attestation in the ledger no generated page or paper help line speaks of a read other than a program's without denying it. In validate through `make check-paper-read-accounts` (D217), and in `make test` (tests/test_paper_rc_reconcile.py).
	python3 scripts/paper_rc_reconcile.py --check

paper-read-accounts:  ## Offline (D217), a phase of the close order (docs/CLOSE-CHAIN.md): rerender, in order, the handoff's statement about the candidate record, docs/PAPER-READ-COVERAGE.{json,md}, docs/PAPER-READ-DEBT.{json,md} and docs/PAPER-RC-RECONCILE.{json,md} from the committed records. After a paper edit they then say the record is stale and the page account is of an earlier paper. Reads no page and no PDF, measures nothing, and writes no read into the ledger: no page gains a reader of either kind by it.
	python3 scripts/paper_release_candidate.py --status
	python3 scripts/paper_read_coverage.py --render
	python3 scripts/paper_read_debt.py --render
	python3 scripts/paper_rc_reconcile.py

check-paper-read-accounts:  ## Offline, in validate (D217), writes nothing: the four checks of the page accounts as one (check-paper-rc-status, check-paper-read-coverage, check-paper-read-debt, check-paper-rc-reconcile), with one line that gives a program's reads and a person's as two counts, never added. A stale candidate record passes when every file calls it stale. In a clone without the candidate commit nothing is compared and it says so; CLOSE=1, asked of a closed head, refuses that.
	python3 scripts/paper_rc_reconcile.py --accounts $(if $(CLOSE),--close)

paper-person-read-owner-packet:  ## Offline (D225): write docs/PAPER-PERSON-READ-OWNER-PACKET.{json,md}, the owner's executable packet for the absent full-person paper read: page accounting, attestation schema, negative and rollback controls. Reads no page, writes no attestation, and simulates no person's read.
	python3 scripts/paper_person_read_owner_packet.py --write

check-paper-person-read-owner-packet:  ## Offline (D225): the owner packet is what the committed records give, holds no boolean, and every malformed-attestation control is refused. Writes nothing and records no read. Not a prerequisite of validate: tests/test_paper_person_read_owner_packet.py holds it inside `make test`.
	python3 scripts/paper_person_read_owner_packet.py --check

coverage-accounting: ## Offline: docs/COVERAGE-ACCOUNTING.md and data/coverage_accounting.json still equal a fresh run over the committed records.
	python3 scripts/coverage_accounting.py --check

coverage-probe: ## Network, read-only: re-snapshot public Hub metadata for the builddotai releases, then regenerate the ledger.
	python3 scripts/probe_upstream_releases.py
	python3 scripts/coverage_accounting.py

check-prose-figures: ## Every figure in prose still equals the file that produces it (AGENTS.md rule 2)
	python3 scripts/check_prose_figures.py

margin: ## EXPLORATORY (D079): gold-corrected margin between corpora, vs the published one
	python3 scripts/margin_analysis.py

cluster-posthoc: ## Post-hoc cluster analyses (D091/D092): exact ANOVA ICCs, factory clustering, evaluation cluster sensitivity
	python3 scripts/cluster_posthoc.py

net-overcall: ## Post hoc (D103): exact paired McNemar test of net over-calling per judge, task, corpus and batch
	python3 scripts/net_overcall_posthoc.py

rater-review-sensitivity: ## Post hoc (D142): the direction-of-error tests with the blind review labels standing in for the primary ones on the 36 reviewed frames, and how many rater reversals each pooled test tolerates. No label or published figure changes.
	python3 scripts/rater_review_sensitivity_posthoc.py

deff-jackknife-coverage: ## Post hoc (D182): simulated coverage of D171's normal jackknife intervals on the design effects, in six populations per cell, with alternative intervals for the observed data. Run after `make cluster-posthoc`. `--check` compares without writing.
	python3 scripts/deff_jackknife_coverage_posthoc.py

deff-interval-calibration: ## Post hoc, exploratory (D206): whether any of ten intervals on a design effect holds its level, and how often each reading of the paper would be made in a population where it is false; ten populations per cell, with controls. Run after `make deff-jackknife-coverage`. Minutes on one core. Writes the file and the receipt of the run (D220), which `make check-deff-interval-freshness` holds the tree to.
	python3 scripts/deff_interval_freshness.py --regenerate

check-deff-interval-freshness: ## D220: the generator of data/deff_interval_calibration_posthoc.json, every module it imports, every file it reads and the file itself are those of the last full run, by hash against docs/observations/deff-interval-calibration/receipt.json. Simulates nothing; a second or less. Fails on stale evidence, and only `make deff-interval-calibration` clears it.
	python3 scripts/deff_interval_freshness.py --check

check-deff-interval-full: ## D220, minutes on one core, not in validate: one full run of the D206 simulation compared byte for byte with the committed file, and the receipt compared with the tree. Writes nothing. CELL=arm/task/level rebuilds that cell alone.
	python3 scripts/deff_interval_freshness.py $(if $(CELL),--replay-cell $(CELL),--full-check)

judge-error-dependence: ## Post hoc (D158): agreement between the two judges and the dependence of their errors against the primary labels, with exact tests of independence given the rater's label and the corpus. No label or published figure changes.
	python3 scripts/judge_error_dependence_posthoc.py

ppi-coverage: ## Post hoc (D113, D119): simulated coverage of the nominal 95% PPI++ intervals at the gold sizes held, in four populations and under overdispersion, with a judge-free exact test of the margins
	python3 scripts/ppi_coverage_posthoc.py

ppi-coverage-profile: ## Post hoc (D133): D119's coverage along the whole Clopper-Pearson bound path, with clustered gold frames, and its exact test under a common design effect. Run after `make ppi-coverage`.
	python3 scripts/ppi_coverage_profile_posthoc.py

ppi-coverage-surface: ## Post hoc (D143, rebuilt as D155): D133's coverage over the two-row surface of bound populations, the interval's coverage of the truth under rater error, and D119's exact test with overdispersed counts and no rounding. Run after `make ppi-coverage-profile`.
	python3 scripts/ppi_coverage_surface_posthoc.py

ppi-surface-kernel-experiment: ## Not a gate (D155): the exact block of the file above under D143's rule and D155's, across the BLAS kernels, numpy dispatch and thread counts this CPU offers. FULL=1 also builds the whole file per condition.
	python3 scripts/ppi_surface_kernel_experiment.py $(if $(FULL),--full,) --out docs/observations/ppi-surface/kernel-experiment.json

ppi-surface-independence-audit: ## Not a gate (D165): the two simulated blocks of the file above, stage by stage (the library's numbers, the draws, the estimates, the comparisons, the rounding), under the conditions this CPU offers and with the library's numbers moved by units in the last place. EMULATOR="label=command" adds a CPU an instruction-set emulator presents.
	python3 scripts/ppi_surface_independence_audit.py $(if $(EMULATOR),--emulator "$(EMULATOR)",) --out docs/observations/ppi-surface/independence-audit.json

ppi-surface-drift-reconstruction: ## Not a gate (D165): D143's exact block under each BLAS kernel family this CPU runs, and under EMULATOR="label=command" if given, each set beside the one line D150's refusing run logged. Needs D143's commit in the clone.
	python3 scripts/ppi_surface_drift_reconstruction.py $(if $(EMULATOR),--emulator "$(EMULATOR)",) $(if $(EMULATED_THREADS),--emulated-threads $(EMULATED_THREADS),) $(if $(EMULATOR_VERSION),--emulator-version "$(EMULATOR_VERSION)",) --out docs/observations/ppi-surface/drift-reconstruction.json

coverage-caveat: ## D120: rewrite the PPI++ coverage caveat in README, WRITEUP, the blog draft and HANDOFF from data/ppi_coverage_posthoc.json. Run after `make ppi-coverage`.
	python3 scripts/render_coverage_caveat.py

check-coverage-caveat: ## D120: fail if a document's coverage caveat is not what data/ppi_coverage_posthoc.json renders, or the artifact no longer supports its wording.
	python3 scripts/render_coverage_caveat.py --check

posthoc-companion: ## D147: write the post-hoc companions MEASUREMENT_CARD.POSTHOC.json and space/public/data/posthoc_caveats.json from the committed card and data/ppi_coverage_posthoc.json. Run after `make card`. Writes no registered surface.
	python3 scripts/emit_posthoc_companion.py

check-posthoc-companion: ## D147: fail if a post-hoc companion is missing, stale against the card or the simulation, or no longer supported by the artifact.
	python3 scripts/emit_posthoc_companion.py --check

h6-diagnostics: ## EXPLORATORY (D104): why H6 failed and where the result stops, from committed predictions; renders docs/H6-NEGATIVE-DIAGNOSTICS.md
	python3 scripts/h6_negative_diagnostics.py

h6-all-labels: ## POST HOC (D114): the committed probe and cascade rule on all 153 primary labels; never writes the registered record data/rung1_distillation.json. `H6_ALL_ARGS=--extract` re-derives the predictions (network)
	python3 scripts/h6_all_labels_posthoc.py $(H6_ALL_ARGS)

uncertainty: ## EXPLORATORY (D108, extended by D239): cluster-robust/jackknife design effects, prompt-variant bounds, abstention/calibration and PPI++ variance-only cluster decomposition; writes data/uncertainty_sensitivity.json and docs/UNCERTAINTY-SENSITIVITY.md
	python3 scripts/uncertainty_sensitivity.py

inter-rater-v2: ## docs/PREREG-V2.md R2-G1/R2-G2: inter-rater agreement and error direction against the second rater. Usage: make inter-rater-v2 RATER=<r2> [R1=caio] [ADJUDICATION_SKIPPED=1]
	python3 scripts/inter_rater_v2.py $(if $(RATER),--r1 "$(R1)" --r2 "$(RATER)") $(if $(ADJUDICATION_SKIPPED),--adjudication-skipped)

r2-audit: ## docs/R2-TOOLING.md: frozen inputs, blinding, and one rater's store against its audit log. Usage: make r2-audit [RATER=<r2>]
	python3 scripts/r2_audit.py $(if $(RATER),--rater "$(RATER)" --strict)

r2-verify-inputs: ## docs/R2-RUNBOOK.md: the rubric, the second registration and both manifests match docs/R2-INPUTS.sha256. Needs sha256sum only, no Python.
	sha256sum -c docs/R2-INPUTS.sha256

r2-preflight: ## docs/R2-RUNBOOK.md: dry run before a rater sits down. Shows no frame, writes no label. Usage: make r2-preflight RATER=<r2> [MANIFEST=V2-R2-153|V2-EXTRA-117] [PASS=primary|retest] [IMAGES=1]
	@test -n "$(RATER)" || { echo "r2-preflight: RATER=<rater id> is required" >&2; exit 2; }
	python3 scripts/r2_preflight.py --rater "$(RATER)" --pass $(PASS) $(if $(MANIFEST),--manifest "$(MANIFEST)") $(if $(IMAGES),--images) --strict

r2-audit-export: ## docs/R2-RUNBOOK.md: strict audit of a finished stage, written once to data/labels/<rater>/audit_export.<STAGE>.json. Usage: make r2-audit-export RATER=<r2> STAGE=<name> [PRIOR=<earlier export>]
	@test -n "$(RATER)" -a -n "$(STAGE)" || { echo "r2-audit-export: RATER=<rater id> and STAGE=<name> are required" >&2; exit 2; }
	@test ! -e "data/labels/$(RATER)/audit_export.$(STAGE).json" || { echo "r2-audit-export: data/labels/$(RATER)/audit_export.$(STAGE).json exists; an export is written once per stage. Pick a new STAGE." >&2; exit 2; }
	python3 scripts/r2_audit.py --rater "$(RATER)" --strict $(if $(PRIOR),--prior-export "$(PRIOR)") --out "data/labels/$(RATER)/audit_export.$(STAGE).json"

r2-rehearsal: ## docs/R2-RUNBOOK.md: run the whole second-rater workflow and its failure modes in a scratch checkout with nobody answering; rewrite docs/R2-REHEARSAL.{json,md}. Writes no label.
	python3 scripts/r2_rehearsal.py

check-r2-rehearsal: ## The committed docs/R2-REHEARSAL.{json,md} are what a rehearsal run writes now, and no step differs from the runbook.
	python3 scripts/r2_rehearsal.py --check

r2-execution-readiness: ## docs/R2-EXECUTION-READINESS.md: rewrite the operator-only recruitment, blinding, hash-verification, audit-continuity and power-implications package. Reads no label store and simulates no label.
	python3 scripts/r2_execution_readiness.py

check-r2-execution-readiness: ## The committed docs/R2-EXECUTION-READINESS.{json,md} are what the command writes now.
	python3 scripts/r2_execution_readiness.py --check

# docs/R2-CONFLICTS.md: the owner's commands for R2 conflicts C1 and C2. None is part of `validate`:
# each reads a label store as it is on the day, and none decides a conflict.
.PHONY: r2-conflicts-status r2-stage-packet r2-import-check r2-consistency
r2-conflicts-status: ## docs/R2-CONFLICTS.md: which rater's pass file is sealed and what is labelled on which manifest. Reads; writes nothing.
	python3 scripts/r2_conflicts.py status

r2-stage-packet: ## docs/R2-CONFLICTS.md: before a stage, record the store, the inputs and the seeded order's digest, and write the session sheet. No answer, no frame id. Usage: make r2-stage-packet RATER=<id> MANIFEST=<stem> OUT=<dir outside data/labels> [PASS=primary|retest]
	@test -n "$(RATER)" -a -n "$(MANIFEST)" -a -n "$(OUT)" || { echo "r2-stage-packet: RATER=<rater id>, MANIFEST=<stem> and OUT=<dir> are required" >&2; exit 2; }
	python3 scripts/r2_conflicts.py packet --rater "$(RATER)" --pass $(PASS) --manifest "$(MANIFEST)" --out "$(OUT)"

r2-import-check: ## docs/R2-CONFLICTS.md: after a stage, hold the store to its packet: the earlier file is the beginning of this one (C1), the labels follow the order seeded for the packet's own manifest (C2), and every added record has its event in the labelling CLI's log. Writes no label and no lock line. Usage: make r2-import-check PACKET=<dir>/packet.json [COMPLETE=1] [OUT=<file>]
	@test -n "$(PACKET)" || { echo "r2-import-check: PACKET=<dir>/packet.json is required" >&2; exit 2; }
	python3 scripts/r2_conflicts.py import-check --packet "$(PACKET)" $(if $(COMPLETE),--require-complete) $(if $(OUT),--out "$(OUT)")

r2-consistency: ## docs/R2-CONFLICTS.md: one rater's own files against each other (ids, rubric revision, repeats, time order, stages not interleaved, retest after primary and by how long). Compares no answers. Usage: make r2-consistency RATER=<id> [GAP_DAYS=7] [OUT=<file>]
	@test -n "$(RATER)" || { echo "r2-consistency: RATER=<rater id> is required" >&2; exit 2; }
	python3 scripts/r2_conflicts.py consistency --rater "$(RATER)" $(if $(GAP_DAYS),--min-separation-days $(GAP_DAYS)) $(if $(OUT),--out "$(OUT)")

.PHONY: r2-adjudication-design check-r2-adjudication-design r2-adjudication-packet r2-stage-chain r2-adjudication-dry-run check-r2-adjudication-dry-run r2-power check-r2-power r2-power-rederive check-r2-power-rederive r2-power-interval-rederive check-r2-power-interval-rederive check-r2-power-interval-replay r2-adjudication-adversarial check-r2-adjudication-adversarial r2-owner-packet check-r2-owner-packet
r2-power: ## docs/R2-ADJUDICATION.md: rewrite docs/R2-POWER-DESIGN.json, the design arithmetic past R2-G1's point estimate: the exact hand-count tolerance, the registered bootstrap interval on hypothetical tables at the bar, and the probability of R2-G2's verdict on a grid of hypothetical rates. Reads the first rater's labels as category counts only; no judge output, no result file. Decides nothing. Half a minute.
	python3 scripts/r2_power.py

check-r2-power: ## The committed docs/R2-POWER-DESIGN.json is what the command writes now.
	python3 scripts/r2_power.py --check

r2-power-rederive: ## docs/R2-ADJUDICATION.md: work every number of docs/R2-POWER-DESIGN.json out again by a program that shares no code with scripts/r2_power.py, and rewrite docs/R2-POWER-REDERIVATION.json with how many values were compared, by which route, and each that differs. Also runs the registered interval function on every table (minutes, one process). Hypothetical tables only; decides nothing. Exit 1 if a value differs.
	python3 scripts/r2_power_rederive.py

check-r2-power-rederive: ## The committed docs/R2-POWER-REDERIVATION.json is what the second derivation finds now (about ten seconds; the registered-function count is carried forward only while the files it was run on have the recorded digests), and no value differs.
	python3 scripts/r2_power_rederive.py --check

r2-power-interval-rederive: ## docs/R2-ADJUDICATION.md: derive the registered interval of docs/R2-POWER-DESIGN.json a second time. Replays the resampling stream in a generator written in the script (no numpy.random), compares every interval end, point estimate and sentence with the exact result, places every end in the bootstrap's law over seeds, and rewrites docs/R2-POWER-INTERVAL-REDERIVATION.json. Hypothetical tables only; decides nothing. Minutes, one process. Exit 1 if a value differs.
	python3 scripts/r2_power_interval_rederive.py

check-r2-power-interval-rederive: ## The committed docs/R2-POWER-INTERVAL-REDERIVATION.json is what the command writes now, and no value differs. Minutes: the law is computed again.
	python3 scripts/r2_power_interval_rederive.py --check

check-r2-power-interval-replay: ## The same record, its law block aside, against the replay alone. Seconds.
	python3 scripts/r2_power_interval_rederive.py --check --replay-only

r2-adjudication-adversarial: ## docs/R2-ADJUDICATION.md: alter a finished placeholder stage the way someone who wanted the chain to say stands would, case by case, in a scratch directory; rewrite docs/R2-ADJUDICATION-ADVERSARIAL.json with what the chain says of each, including the cases it does not catch without a digest from the entry. Placeholder answers under made-up rater ids; no label, no judge output. Exit 1 if a case differs from the line it is held to.
	python3 scripts/r2_adjudication.py adversarial

check-r2-adjudication-adversarial: ## The committed docs/R2-ADJUDICATION-ADVERSARIAL.json is what the command writes now, and no case differs.
	python3 scripts/r2_adjudication.py adversarial --check

r2-owner-packet: ## docs/R2-ADJUDICATION.md: rewrite docs/R2-OWNER-PACKET.md, one page for the owner, from the committed design, power and adversarial records and the taxonomy. Decides nothing and fills in no line.
	python3 scripts/r2_adjudication.py owner-packet

check-r2-owner-packet: ## The committed docs/R2-OWNER-PACKET.md is what the command writes from the committed records now.
	python3 scripts/r2_adjudication.py owner-packet --check

r2-adjudication-design: ## docs/R2-ADJUDICATION.md: rewrite docs/R2-ADJUDICATION-DESIGN.json, the C1/C2 taxonomy and the design arithmetic of R2-G1 on hypothetical second raters. Reads the first rater's labels as category counts only; no judge output. Decides nothing.
	python3 scripts/r2_adjudication.py design

check-r2-adjudication-design: ## The committed docs/R2-ADJUDICATION-DESIGN.json is what the command writes now.
	python3 scripts/r2_adjudication.py design --check

r2-adjudication-packet: ## docs/R2-ADJUDICATION.md: before the consensus pass, the stage packet plus what it does not hold: the manifest's form and lock line, both raters complete, their files' digests, the options the owner declares; and a skeleton of the decision entry. Compares no answers. Usage: make r2-adjudication-packet RATER=<r2> MANIFEST=V2-ADJUDICATE-153 OUT=<dir outside data/labels> [R1=caio] [C1=C1-A|C1-B] [C2=C2-A|C2-B]
	@test -n "$(RATER)" -a -n "$(MANIFEST)" -a -n "$(OUT)" || { echo "r2-adjudication-packet: RATER=<second rater id>, MANIFEST=<stem> and OUT=<dir> are required" >&2; exit 2; }
	python3 scripts/r2_adjudication.py packet --r1 "$(R1)" --r2 "$(RATER)" --manifest "$(MANIFEST)" --out "$(OUT)" $(if $(C1),--c1 "$(C1)") $(if $(C2),--c2 "$(C2)")

r2-stage-chain: ## docs/R2-ADJUDICATION.md: a stage directory (packet, adjudication packet, import report) against the checkout now; prints the stage's state under the taxonomy (stands, unfinished, reversed, void) and which declared option a failure reverses. With PIN_STAGE, PIN_ADJ or PIN_REPORT, also against the digests the decision entry holds. Usage: make r2-stage-chain DIR=<dir> [OPTION=C1-B] [OUT=<file>] [PIN_STAGE=<sha256>] [PIN_ADJ=<sha256>] [PIN_REPORT=<sha256>]
	@test -n "$(DIR)" || { echo "r2-stage-chain: DIR=<stage directory> is required" >&2; exit 2; }
	python3 scripts/r2_adjudication.py verify-chain --dir "$(DIR)" $(if $(OPTION),--option "$(OPTION)") $(if $(OUT),--out "$(OUT)") $(if $(PIN_STAGE),--pin-stage-packet "$(PIN_STAGE)") $(if $(PIN_ADJ),--pin-adjudication-packet "$(PIN_ADJ)") $(if $(PIN_REPORT),--pin-import-report "$(PIN_REPORT)")

r2-adjudication-dry-run: ## docs/R2-ADJUDICATION.md: execute the owner's order of work for C1-B and C2-B and each reversal in a scratch directory with a stub typing placeholders; rewrite docs/R2-ADJUDICATION-DRYRUN.json. Writes no label.
	python3 scripts/r2_adjudication.py dry-run

check-r2-adjudication-dry-run: ## The committed docs/R2-ADJUDICATION-DRYRUN.json is what a dry run writes now, with no step differing.
	python3 scripts/r2_adjudication.py dry-run --check

check-reproduction: ## Re-run every offline analysis step; fail unless it rewrites the committed result files byte for byte (docs/REPRODUCTION.md)
	python3 scripts/check_reproduction.py

setup: ## Fresh clone: build .venv (Python 3.11) from constraints.txt with every extra `make validate` needs. Activate it afterwards.
	@command -v $(PYTHON311) >/dev/null || { echo "setup: $(PYTHON311) not found. vernier needs Python >= 3.11 (pyproject.toml); set PYTHON311=/path/to/python3.11" >&2; exit 1; }
	$(PYTHON311) -m venv .venv
	.venv/bin/python -m pip install --upgrade pip
	.venv/bin/python -m pip install -e ".[dev,data,stats,probes,judges,cloud]" -c constraints.txt
	@echo "setup: done. Run '. .venv/bin/activate' and then 'make validate'."

check-label-rules: ## Report human labels breaking a machine-checkable RUBRIC.md rule (D078)
	python3 scripts/check_label_rules.py

check-stale-prose:  ## D050/REVIEW.md R10: fail if a retired design (e.g. the pre-D042 multi-judge panel) is still described as current anywhere public.
	python3 scripts/check_stale_prose.py

check-judge-wording:  ## D174: fail if a public sentence offers a model judge as "independent" without qualifying it in that sentence (D158, D162: the two judges are scored on the same frames against the same rater and their errors overlap). Reads the files git tracks (`git ls-files`), as they stand in the work tree; untracked files are named and not read (`python3 scripts/check_judge_independence_wording.py --include-untracked` reads them). Not a prerequisite of validate: tests/test_check_judge_independence_wording.py runs the same scan inside `make test`, which is one, and holds that placement.
	python3 scripts/check_judge_independence_wording.py

hf-dataset:    ## Build the Hugging Face dataset release under hf/dataset/ from committed data/ (no images).
	python3 scripts/export_hf_dataset.py

hf-model:      ## Build the Hugging Face model release (rung-1 probe + card) under hf/model/.
	python3 scripts/export_hf_model.py

hf-plan:       ## NETWORK, read-only: stage the three Hub repositories, compare each with what the Hub serves, rewrite docs/HF-PUBLISH-PLAN.{json,md} (D115). Run `make space` first, on a committed tree. Not part of validate; validate fails when the plan no longer describes the tree (D125).
	python3 scripts/hf_publish.py

hf-publish:    ## UPLOADS (needs HF_TOKEN): apply the plan, one commit per Hub repository, then re-compare. Refuses on a failing check or a dirty tree.
	python3 scripts/hf_publish.py --upload

hf-package:    ## NETWORK, read-only (D124): `hf-plan`, plus the exact staged bytes, the plan and SHA256SUMS under hf/package/ (gitignored). Run `make space` first.
	python3 scripts/hf_publish.py --package hf/package

hf-package-verify:  ## Offline (D124): re-hash hf/package/ against its plan and re-run the correction checks on its bytes.
	python3 scripts/hf_publish.py --verify-package hf/package

# `datasets` is not one of this project's extras. Point DATASETS_PYTHON at an interpreter that
# has it and this package, e.g. a scratch venv: pip install -e ".[data]" datasets pyyaml.
DATASETS_PYTHON ?= python3
hf-package-offline:  ## Offline (D137; needs node via `make space` first): stage the three trees from this checkout, refuse unless every file has the bytes the committed plan names, write them with that plan to hf/package/. Observes nothing on the Hub.
	python3 scripts/hf_publish.py --rebuild-package hf/package

hf-plan-continuity:  ## Offline, uploads nothing (D190): rewrite docs/HF-PLAN-CONTINUITY.{json,md}, what changed from each committed publish plan to the next, file by file, from git objects. Run after the commit that holds a retaken plan.
	python3 scripts/hf_plan_continuity.py

check-hf-plan-continuity:  ## Offline, writes nothing (D190): the continuity record is what the history through its last plan gives, and it says whether a later plan is not covered. FRESH=1 fails (exit 2) when one is. Not part of `validate`; `test` holds the record to its history.
	python3 scripts/hf_plan_continuity.py --check $(if $(FRESH),--fresh,)

hf-plan-drift:  ## Offline, writes nothing, not a gate (D190): what a retake of the publish plan would find changed in the Space (tracked files, the leaves of stats.json, build inputs, the decision count) and whether the availability snapshot still describes this tree. Ask it before a push.
	python3 scripts/hf_plan_continuity.py --drift

check-space-build:  ## Offline (D137; run `make space` first): the built Space is, file for file, the bytes docs/HF-PUBLISH-PLAN.json names. Standard library only; CI's `space` job runs it.
	python3 scripts/check_space_build.py

hf-load-check: ## Needs `datasets` (D124): load every config of the staged dataset as a reader would; rewrite docs/HF-DATASET-LOAD.json.
	$(DATASETS_PYTHON) scripts/hf_publish.py --load-check

hf-publish-dry-run:  ## Offline, no credential (D145): run the upload path on hf/package/ with huggingface_hub's own operations and a recording stand-in for the API; print the commits it would send. Sends nothing.
	python3 scripts/hf_publish.py --dry-run-upload hf/package

hf-load-verify:  ## Needs `datasets` (D145): load every config from hf/package/dataset/ and compare with docs/HF-DATASET-LOAD.json. Writes nothing.
	$(DATASETS_PYTHON) scripts/hf_publish.py --load-check --verify --from-package hf/package

hf-ready:      ## ONE COMMAND, offline, no credential, uploads nothing (D145; needs node): build the Space, hold it to the plan, rebuild hf/package/ from this checkout, verify it, dry-run the upload, and load the dataset where DATASETS_PYTHON has `datasets`.
	$(MAKE) space
	$(MAKE) check-space-build hf-package-offline hf-package-verify hf-publish-dry-run
	@if $(DATASETS_PYTHON) -c "import datasets" 2>/dev/null; then $(MAKE) hf-load-verify; \
	else echo "hf-ready: NOT RUN: the dataset load check ($(DATASETS_PYTHON) has no datasets; set DATASETS_PYTHON)"; fi
	@echo "hf-ready: hf/package/ is the committed plan's bytes. To publish them: HF_TOKEN=... make hf-publish-package"

hf-publish-package:  ## UPLOADS (needs HF_TOKEN; D145): `hf-ready`, then send exactly hf/package/, one commit per Hub repository, after observing the Hub again. Refuses before building anything when no token is set.
	@test -n "$$HF_TOKEN$$HUGGING_FACE_HUB_TOKEN" || { echo "hf-publish-package: needs HF_TOKEN; nothing was built or uploaded" >&2; exit 2; }
	$(MAKE) hf-ready
	python3 scripts/hf_publish.py --upload --from-package hf/package

hf-operator-sheet:  ## Offline, uploads nothing (D196): print the operator sheet for the committed publish plan: each step, the digests and revisions it must show, what the upload makes public, and the commits that would undo it. Not committed; the procedure in words is docs/HF-PUBLISH-RUNBOOK.md.
	python3 scripts/hf_operator.py --sheet

hf-operator-preflight:  ## Offline, no credential, writes nothing, not a gate (D196): every digest link from the committed plan to hf/package/ and .hub-rollback/. Exit 2 unless READY FOR THE OWNER. The Hub is not asked.
	python3 scripts/hf_operator.py --preflight

hf-rollback-snapshot:  ## NETWORK, anonymous, read-only (D196): fetch every file the Hub serves at the revisions the committed plan observed into .hub-rollback/ (gitignored), keeping a file only when it is the one the plan lists. Take it before an upload; a rollback needs it.
	python3 scripts/hf_operator.py --snapshot .hub-rollback

hf-rollback-verify:  ## Offline (D196): .hub-rollback/ holds exactly the bytes its record names, at the revisions the committed plan observed.
	python3 scripts/hf_operator.py --verify-snapshot .hub-rollback

hf-rollback-dry-run:  ## Offline, no credential (D196): the commits that would undo a publish of the committed plan from .hub-rollback/, run where no connection can be opened. Sends nothing. The rollback itself has no make target: docs/HF-PUBLISH-RUNBOOK.md.
	python3 scripts/hf_operator.py --dry-run-rollback .hub-rollback

hf-failure-rehearsal:  ## Offline, no credential, needs neither the package nor the snapshot (D208): each place the upload of the committed plan can stop, the commits that would undo it from there, and whether a repeat is refused. Sends nothing; exit 1 when an undo is not the accepted commits inverted.
	python3 scripts/hf_operator.py --rehearse-failures

check-hf-publish:  ## Offline (D115, D124): the plan's .md is the rendering of its .json and its staged files are still this tree's (D125); the staged dataset, model and Space data carry the D097 retraction and consistent metadata; every dataset config is loadable as declared and matches the committed load record.
	python3 scripts/hf_publish.py --check

availability:  ## NETWORK, read-only: observe what is deposited/tagged/served and rewrite docs/AVAILABILITY.{json,md} (D106). Run on a committed, pushed tree. Not part of validate; validate fails when the snapshot no longer describes the tree (D125).
	python3 scripts/check_availability.py

snapshot-status:  ## Offline (D125, D136): print the commit and time of each dated snapshot, how far HEAD is past it, whether every repository file it hashed is unchanged, and which document states which observation.
	python3 scripts/snapshot_freshness.py

.PHONY: snapshot-rootcause
snapshot-rootcause:  ## Offline, writes nothing, not a gate: for each dated record that is stale (the availability snapshot, the publish plan, the removal rehearsal's entry number), whether every stale value was its commit's and which later commits moved it (a retake is due), or the record did not describe the commit it names (a defect a retake would hide). Exit 0 fresh, 1 retake due, 2 defect. Ask it before retaking; JSON=1 prints the account as JSON.
	python3 scripts/snapshot_rootcause.py $(if $(JSON),--json,)

postrepair-snapshot-rehearsal:  ## Offline, writes the committed evidence, never the real tree's snapshots (D289): rehearse the post-repair four-file snapshot in a scratch clone — detection of the invalidation, simulated probe writes with genuine renderers, the exact-four-file commit, both fixed-point checks, and the negative control. SCRATCH= sets the scratch path. Uploads nothing.
	python3 scripts/postrepair_snapshot_rehearsal.py --run "$(or $(SCRATCH),/tmp/postrepair-snapshot-rehearsal-scratch)"

check-postrepair-snapshot-rehearsal:  ## Offline, writes nothing: the committed rehearsal evidence holds and its .md is the rendering of its .json. Runs no rehearsal.
	python3 scripts/postrepair_snapshot_rehearsal.py --check

check-release-metadata:  ## Offline (D106, D125, D136): CITATION.cff, .zenodo.json, the paper, the release docs and docs/AVAILABILITY.json agree, the snapshot still describes this tree, and each sentence saying what a snapshot observed agrees with it; reproduction commands are real targets.
	python3 scripts/check_release_metadata.py

check-paper-stamp:  ## D111: the committed paper/generated/provenance.tex names the content commit, so `make paper` changes no tracked file.
	python3 scripts/export_paper_tables.py --check-stamp

release: check-paper-stamp  ## Build the deterministic public bundles + RELEASE_INDEX.json + SHA256SUMS under release/dist/. Uploads nothing (docs/RELEASE.md).
	python3 scripts/build_release.py

release-verify: ## Re-hash release/dist/ against its own index and checksums.
	python3 scripts/build_release.py --verify release/dist

validate: privacy-gate secret-scan check-frozen check-ci-workflow check-ci-observations check-ci-runs-status check-evidence-archive check-evidence-path-portability release-hygiene test typecheck fixtures check-focused-pytest-command-manifest check-replay-scope-provenance check-stale-prose check-prose-figures check-coverage-caveat check-posthoc-companion coverage-accounting check-release-metadata check-paper-rc-status check-paper-read-accounts check-hf-publish check-deterministic check-reproduction check-r2-rehearsal check-deff-interval-freshness check-registered-boundaries  ## All gates: structure, no placeholders, internal consistency, privacy, secrets, freeze, no stale design language, reproducible artifacts, CI still covering them.

validate-log:  ## Run `make -k validate` under the validation-log-v2 provenance envelope; writes scratch/validate-<head>.log (D236).
	python3 scripts/validation_log.py run --output scratch/validate-$$(git rev-parse --short=12 HEAD).log -- make -k validate

# docs/PRIVACY-CI.md describes each of the five gates below, what it cannot see, and how CI
# runs the history-wide forms.
privacy-gate:  ## Fail loudly if docs/private/ is unignored, tracked, stageable, in history, symlinked, or quoted in a public file.
	python3 scripts/privacy_gate.py

secret-scan:  ## Fail if a tracked file carries a credential-shaped string. `python3 scripts/secret_scan.py --history` scans every commit.
	python3 scripts/secret_scan.py

# The one history waiver (D109) and its removal (D123, docs/HISTORY-WAIVER-CLEANUP.md). None of
# these deletes a branch, pushes or changes a ref; none is part of validate, since what they
# read is the set of refs a clone holds, not the commit under test.
waiver-cleanup-check:  ## Offline, writes nothing: re-verify that the waived blob is integrated and recoverable, rerun the rehearsal, compare with the committed report.
	python3 scripts/history_waiver_cleanup.py verify --check

waiver-cleanup-observe:  ## NETWORK, read-only (one `git ls-remote`): recompute the evidence and rewrite docs/HISTORY-WAIVER-CLEANUP.{json,md}.
	python3 scripts/history_waiver_cleanup.py verify --remote

waiver-removal:  ## NETWORK, read-only; edits tracked files. Owner, after deleting the branch: remove the waiver. Refuses while any ref reaches the waived blob.
	python3 scripts/history_waiver_cleanup.py apply-removal

# What D123's report left open (D138, docs/HISTORY-WAIVER-FOLLOWUP.md). The check is offline and
# also runs inside the test suite; the other three write the two follow-up files and nothing else.
waiver-followup-check:  ## Offline, writes nothing: the follow-up page is the rendering of its record and no recorded check failed.
	python3 scripts/history_waiver_followup.py check

waiver-followup-clone:  ## Offline: judge the hand-merged Makefile of the waived branch rule by rule.
	python3 scripts/history_waiver_followup.py clone

waiver-followup-github:  ## NETWORK, read-only: forks, pull requests, branch protection and GitHub's compare for the waived branch. HEAD must be pushed.
	python3 scripts/history_waiver_followup.py github

waiver-followup-rehearse:  ## Offline, slow: the whole post-delete path (waiver-removal, space-stats, validate -k) in a scratch remote and clone. Deletes nothing here.
	python3 scripts/history_waiver_followup.py rehearse-removal --validate

# The owner's side, checked by a program (D168, docs/HISTORY-WAIVER-OWNER-CHECK.md). None of these
# deletes a branch, pushes to the remote or changes one of its refs; the rehearsal's one delete is
# of a branch of a scratch repository it makes.
waiver-owner-preflight:  ## NETWORK, read-only, writes nothing. Owner, before deleting the branch (runbook step 1): every precondition asked again; ends in GO or NO-GO.
	python3 scripts/history_waiver_owner.py preflight

waiver-owner-postdelete:  ## NETWORK, read-only, writes nothing. Owner, after `make waiver-removal` (runbook step 4): is the removal whole, and which steps are left.
	python3 scripts/history_waiver_owner.py postdelete

waiver-runbook-rehearse:  ## Offline, slow: paste the runbook's command lines, as printed, into a scratch remote and clone (steps 1 to 5 and the way back). Deletes nothing here.
	python3 scripts/history_waiver_owner.py rehearse-runbook

waiver-rehearsal-order:  ## Offline, writes nothing: which of the two rehearsals is not of this checkout, and the order to rerun them in (exit 0 none, 1 some, 2 no order exists).
	python3 scripts/history_waiver_owner.py order

waiver-owner-check:  ## Offline, writes nothing: the owner-check page is the rendering of its record, no recorded step failed, and the rehearsal is of the runbook as it prints now.
	python3 scripts/history_waiver_owner.py check

# The wave-20 terminated post-delete attempt, the second wave-21 interrupted final-head
# attempt and the wave-24 interrupted worker attempt, preserved as interruption evidence.
# These targets only write or check the classifications from committed bytes; none harvests
# `/tmp` again or starts or reruns a rehearsal.
waiver-interruption-evidence:  ## Offline: rewrite the interruption classifications from the committed wrapper, harvest and preserved copy bytes.
	python3 scripts/waiver_interruption_evidence.py --write
	python3 scripts/waiver_second_interruption_evidence.py --write
	python3 scripts/w24_postdelete_interruption_evidence.py --write

check-waiver-interruption-evidence:  ## Offline, writes nothing: the interrupted attempts are byte-preserved and none is read as a completed positive or negative rehearsal.
	python3 scripts/waiver_interruption_evidence.py --check
	python3 scripts/waiver_second_interruption_evidence.py --check
	python3 scripts/w24_postdelete_interruption_evidence.py --check

w21-waiver-interruption-evidence:  ## Offline: rewrite docs/observations/waiver-rehearsal/w21-interrupted-run.json from the committed harvest; never reruns the attempt.
	python3 scripts/w21_interruption_evidence.py --write

check-w21-waiver-interruption-evidence:  ## Offline, writes nothing: the second wave-21 attempt is interruption evidence, not a completed positive or negative rehearsal.
	python3 scripts/w21_interruption_evidence.py --check

# The integration execution package for the real post-delete validation rehearsal. These
# targets only write or check the package; neither starts the rehearsal.
postdelete-execution-readiness:  ## Offline: dependency-closed fixed-point rewrite of docs/POSTDELETE-EXECUTION-READINESS.{json,md}; runs no rehearsal.
	python3 scripts/postdelete_execution_readiness.py --write

check-postdelete-execution-readiness:  ## Offline, writes nothing: the dependency-closed package is current; runs no rehearsal.
	python3 scripts/postdelete_execution_readiness.py --check

# The integration execution package for the held-run packet's in-history rehearsal retake.
# These targets only write or check the package; neither starts the multi-clone rehearsal.
heldrun-rehearsal-readiness:  ## Offline: rewrite docs/HELD-RUN-REHEARSAL-EXECUTION-READINESS.{json,md}; runs no rehearsal.
	python3 scripts/heldrun_rehearsal_execution_readiness.py --write

check-heldrun-rehearsal-readiness:  ## Offline, writes nothing: the package is current; runs no rehearsal.
	python3 scripts/heldrun_rehearsal_execution_readiness.py --check

# The completed wave-19 and first wave-21 post-delete rehearsals that did not hold. These
# targets only write or check the preserved-evidence analysis; neither starts or reruns a rehearsal.
postdelete-negative-evidence:  ## Offline: rewrite docs/POSTDELETE-NEGATIVE-EVIDENCE.{json,md} from the harvested failed records and wrapper evidence.
	python3 scripts/postdelete_negative_evidence.py --write

check-postdelete-negative-evidence:  ## Offline, writes nothing: both failed records are visibly carried, classified, byte-pinned and distinct from the pending retake; runs no rehearsal.
	python3 scripts/postdelete_negative_evidence.py --check

# The dependency contract under which full validation is evidence at all. These targets write,
# check or probe the contract only; none installs packages or starts a rehearsal/validation run.
heavyweight-environment-contract:  ## Offline: rewrite docs/HEAVYWEIGHT-ENVIRONMENT-CONTRACT.{json,md} from the dependency declarations and preserved wave-22 log.
	python3 scripts/heavyweight_environment_contract.py --write

check-heavyweight-environment-contract:  ## Offline, writes nothing: the dependency contract and wave-22 environment/content classification are current.
	python3 scripts/heavyweight_environment_contract.py --check

heavyweight-environment-preflight:  ## Offline, writes nothing: probe this Python for the declared DINOv2/typecheck modules; nonzero means provisioning, not negative validation evidence.
	python3 scripts/heavyweight_environment_contract.py --probe

# Every record a waiver change or a decision entry makes stale, the order to retake them in, and
# a run that can be resumed (D168, docs/WAIVER-REHEARSAL-CHAIN.md). None is in validate; none
# pushes, deletes a ref or runs `make validate` itself.
waiver-chain-status:  ## Offline, writes nothing: which record is not of this checkout, and the order to retake them in (exit 0 none, 1 some, 2 no order exists). DEEP=1 also reruns waiver-cleanup-check.
	python3 scripts/waiver_rehearsal_chain.py status $(if $(DEEP),--deep,)

waiver-chain-run:  ## Retake what is stale, in order, stopping where a flag, a commit or a push is needed; run it again to resume. FLAGS="--slow --network --commit" allow the rehearsals, the remote reads, and a commit of each step's own files.
	python3 scripts/waiver_rehearsal_chain.py run $(FLAGS)

waiver-chain-narrow:  ## Offline, minutes, writes no tracked file: the removal in a scratch remote and clone, then the waiver's own test files alone. A probe before the long rehearsal, not a rehearsal.
	python3 scripts/waiver_rehearsal_chain.py narrow

# The owner's decision between the two rules for the rehearsal's reading of `make -k validate`
# (D149's equality; the unmerged floor and counterfactual). Adopts neither and changes no rule.
# None is a prerequisite of validate: tests/test_waiver_rule_decision.py holds the package inside `make test`.
waiver-rule-decision:  ## Offline: rewrite docs/WAIVER-RULE-DECISION.{json,md} from the evidence under docs/observations/waiver-rehearsal/: every run under both rules, the causal chain of the full run that did not hold, the constructed cases, the options and the next rehearsal as steps. Decides nothing.
	python3 scripts/waiver_rule_decision.py --write

check-waiver-rule-decision:  ## Offline, writes nothing: the two files are what `make waiver-rule-decision` writes now and every link of the causal chain stands; ends with NOT DECIDED.
	python3 scripts/waiver_rule_decision.py --check

waiver-rehearsal-preflight:  ## Offline, writes nothing, about a minute: could a full rehearsal started on this commit be decided by anything but the removal? RULE=equality-with-baseline|equality|floor-and-counterfactual LOG=<file outside the tree> [BASELINE=<file from `waiver_rule_decision.py baseline`>]. Ends in GO or NO-GO; never starts the rehearsal.
	python3 scripts/waiver_rule_decision.py preflight --rule $(or $(RULE),equality-with-baseline) $(if $(LOG),--keep-log $(LOG),) $(if $(BASELINE),--baseline $(BASELINE),)

waiver-rehearsal-baseline:  ## Offline, writes nothing tracked, a few minutes of one core: which of the test files the post-delete rehearsal expects to fail already fail on a commit before any removal (COMMIT=, default the commit of the rehearsal record on file; LOG=<file outside the tree>). Decides nothing about D149's rule.
	python3 scripts/waiver_rehearsal_baseline.py $(COMMIT) $(if $(LOG),--keep-log $(LOG),)

waiver-rehearsal-plan:  ## Offline, writes nothing: the next full rehearsal that could decide the unmerged rule, as steps.
	python3 scripts/waiver_rule_decision.py plan

# D149's equality rule against the rehearsals in which the fourth named file passed: probes, every
# corrected rule on every run, controls, consequences. Changes no rule and decides nothing. Not a
# prerequisite of validate: tests/test_waiver_equality_rule_analysis.py holds it inside `make test`.
WAIVER_NAMED_TESTS = tests/test_check_release_metadata.py tests/test_hf_dry_run.py tests/test_hf_publish.py tests/test_snapshot_freshness.py

waiver-equality-rule-analysis:  ## Offline: rewrite docs/WAIVER-EQUALITY-RULE-ANALYSIS.{json,md} from the evidence under docs/observations/waiver-rehearsal/. Decides nothing.
	python3 scripts/waiver_equality_rule_analysis.py --write

check-waiver-equality-rule-analysis:  ## Offline, writes nothing: the two files are what the evidence gives now; ends with NOT DECIDED.
	python3 scripts/waiver_equality_rule_analysis.py --check

waiver-owner-d149-d211:  ## Offline: rewrite docs/WAIVER-OWNER-D149-D211.{json,md} from the runs and probes on file. The owner's package; decides nothing.
	python3 scripts/waiver_owner_decision_package.py --write

check-waiver-owner-d149-d211:  ## Offline, writes nothing: the two files are what the evidence gives now; ends with NOT DECIDED.
	python3 scripts/waiver_owner_decision_package.py --check

owner-decision-dossier:  ## Offline: rewrite docs/OWNER-DECISION-DOSSIER.{json,md}, one hash-linked consolidation of the seven open owner decisions. Decides nothing.
	python3 scripts/owner_decision_dossier.py --write

check-owner-decision-dossier:  ## Offline, writes nothing: the dossier is what the committed evidence gives, carries no boolean, and every consistency check stands. Not a prerequisite of validate: tests/test_owner_decision_dossier.py holds it inside `make test`.
	python3 scripts/owner_decision_dossier.py --check

# The integration-checkout cascade of the owner/postdelete/publication generated artifacts
# (D287): one dependency-aware retake order for everything the final snapshot retake of a close
# order makes stale, and a commit-scoped account of why any of them is stale. Distinct from
# scripts/post_delete_cascade.py, which is the cascade inside the scratch waiver-removal
# rehearsal and is not widened. None of these is part of validate; none decides an owner question.
owner-publication-cascade-plan:  ## Offline, writes nothing: the dependency order of the owner/postdelete/publication artifacts, their inputs, and why.
	python3 scripts/owner_publication_cascade.py plan

owner-publication-cascade:  ## Offline: retake every stale owner/postdelete/publication artifact in dependency order. Writes only the generated artifacts; decides nothing.
	python3 scripts/owner_publication_cascade.py --write

check-owner-publication-cascade:  ## Offline, writes nothing: every artifact in the cascade is current, in dependency order. Not a prerequisite of validate: tests/test_owner_publication_cascade.py holds it inside `make test`.
	python3 scripts/owner_publication_cascade.py --check

owner-publication-cascade-rootcause:  ## Offline, writes nothing, not a gate: for each stale artifact, the exact commits that moved each input since the artifact's own commit (a retake is due), or none did (a defect a retake would hide). Exit 0 current, 1 retake due, 2 defect.
	python3 scripts/owner_publication_cascade.py --rootcause

waiver-fourth-file-probe:  ## Offline, minutes, writes no tracked file: the four named test files on COMMIT as committed and on the tree the removal leaves, in a scratch remote and clone. ID=<name> COMMIT=<sha> OUT=<a directory outside the tree>. A probe, not a rehearsal.
	python3 scripts/waiver_fourth_file_probe.py probe --id $(ID) --commit $(or $(COMMIT),HEAD) --out-dir $(OUT) --tests $(WAIVER_NAMED_TESTS)

# Two locks, both checked: docs/FROZEN.sha256 (docs/PRIVACY-CI.md) and the release lock
# release/FROZEN-INPUTS.sha256 (docs/RELEASE.md), which also pins the upstream prompts.
check-frozen:  ## Frozen registrations, rubric, samples, labels and upstream prompts still match docs/FROZEN.sha256 and release/FROZEN-INPUTS.sha256.
	python3 scripts/check_frozen.py
	python3 scripts/build_release.py --check-frozen

# Last in `validate`, after the generators have run: a registered record a generator rewrote is
# then a digest mismatch here (D121).
check-registered-boundaries:  ## D121: registered records match docs/REGISTERED-RECORDS.sha256; every data/ artifact is classified registered or post hoc; post-hoc files say so, their verdict copies equal the records, and nothing on a registered verdict's path reads one; D132: registered sections of mixed files match docs/REGISTERED-SECTIONS.sha256, every boolean in a derived artifact is accounted for, and no JSON surface or prose file states a verdict against its record.
	python3 scripts/check_registered_boundaries.py

registered-boundary-fuzz:  ## D167: write one leak at a time into a copy of the files the registered-boundary gate reads, run the gate on each, and rewrite docs/REGISTERED-BOUNDARY-FUZZ.{json,md}. Fails on a survivor nobody triaged, a refused control, or a stale acceptance. Seeded; a minute or two.
	python3 scripts/fuzz_registered_boundaries.py --write

check-registered-boundary-fuzz:  ## D167: the same run, compared byte for byte with the committed report. Not part of `validate` (the corpus is drawn from dated snapshots too); `test` holds the report to the gate's and the fuzzer's digests.
	python3 scripts/fuzz_registered_boundaries.py

registered-boundary-fuzz-baseline:  ## D167: today's mutants against the gate as committed at REV (default: the seventh integrated head, which D167 started from; rules 1 to 12), written to docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.{json,md}. A dated comparison, held by no gate.
	python3 scripts/fuzz_registered_boundaries.py --gate-rev $(or $(REV),72dfe94372da67a33f5a37ca679a09167b69e2da) --out docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.json

registered-boundary-survivors:  ## D186: run six closed-world candidate refusals beside the gate, on the committed tree, on the fuzz survivors no gate holds, on the fuzzer's controls and on the third lists, and rewrite docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.{json,md}. Changes no gate. About two minutes.
	python3 scripts/boundary_survivor_prototypes.py --write

check-registered-boundary-survivors:  ## D186: the same run, compared byte for byte with the committed report. Not part of `validate`; `test` holds the report to the digests of the gate, the fuzz report, the candidates and the lists.
	python3 scripts/boundary_survivor_prototypes.py

registered-boundary-adoption:  ## D186's questions, as a package (docs/DECISIONS.md, the owner's package on D186's candidate refusals): build, by program, the gate each of D186's candidates would make, run it on the fuzz corpus, the third lists and the attack lists, rehearse each adoption and its revert in a scratch repository, and rewrite docs/boundary/BOUNDARY-ADOPTION-DECISION.{json,md} with their generated provenance record. Adopts nothing; changes no gate. Several minutes.
	python3 scripts/boundary_adoption_package.py --write

check-registered-boundary-adoption:  ## The same run, compared byte for byte with the committed record and its generated provenance. Not part of `validate`; `test` holds the record to the digests of the gate, the fuzz report, the candidates, the survivors report and the attack lists.
	python3 scripts/boundary_adoption_package.py

registered-boundary-adoption-provenance:  ## Rewrite only the cheap generated provenance record that puts the immutable decision-entry figures beside the current adoption record. Does not rerun the adoption package.
	python3 scripts/boundary_adoption_package.py provenance --write

check-registered-boundary-adoption-provenance:  ## Compare that provenance record byte for byte with a fresh rendering from the committed decision entry and adoption record.
	python3 scripts/boundary_adoption_package.py provenance

registered-boundary-fuzz-rules-1-22:  ## D180: today's mutants against the gate before rule 23 (d649a6c), then lossless JSON compaction (D253; standing findings inverted by reason for the size cap). A dated comparison; no gate regenerates it.
	python3 scripts/fuzz_registered_boundaries.py --gate-rev d649a6cbc911effc341b03667946b882b184473b --out docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json
	python3 scripts/compact_json.py docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json --standing-by-reason

h2-replay:  ## D121, offline, minutes: recompute both registered H2 records from the committed responses and the frozen membership files; `make check-deterministic SLOW=1` compares the bytes.
	python3 scripts/h2_design_effect.py --replay --sample S10k-U --n 10000 --out data/h2_design_effect.S10k-U.json
	python3 scripts/h2_design_effect.py --replay --sample S10k-S --n 10000 --out data/h2_design_effect.S10k-S.json

check-ci-workflow:  ## .github/workflows/ci.yml still triggers on integration branches, runs every required gate unconditionally and in order, and stays read-only and SHA-pinned (docs/CI-COVERAGE.md, D110).
	python3 scripts/check_ci_workflow.py

check-ci-observations:  ## The CI reports committed under docs/observations/ci-runs/ are of runs docs/CI-RUNS.json lists, their artifact digests are their commits', no observation is committed twice, and the DINOv2 tolerances sit within 5-10x of the largest committed measurement, by the one rule in scripts/dinov2_observations.py (D131, D141). A run's reports that rule refuses for the spread between machines are held under docs/observations/ci-runs-held/ and the gate ends with NOT CLOSED; `make check-ci-observations-admit-held` applies the rule to them too (D164).
	python3 scripts/check_ci_observations.py

check-ci-observations-admit-held:  ## D141's rule applied to every committed report, the held ones included. Exits 1 for as long as a run is held under docs/observations/ci-runs-held/: it is the refusal D164 records, not a gate of validate.
	python3 scripts/check_ci_observations.py --admit-held

dinov2-owner-decision:  ## Offline: rewrite docs/DINOV2-OWNER-DECISION.{json,md} from the committed reports and the rule: the evidence, which way the spread between machines moved, and D141's comparison beside each alternative on record. Decides nothing and changes no rule. `python3 scripts/dinov2_owner_decision.py --template <option>` prints the entry the owner writes.
	python3 scripts/dinov2_owner_decision.py --write

check-dinov2-owner-decision:  ## Offline: the two files are what `make dinov2-owner-decision` writes now; ends with NOT DECIDED while a run is held. Not a prerequisite of validate: tests/test_dinov2_owner_decision.py holds the same equality inside `make test`.
	python3 scripts/dinov2_owner_decision.py --check

.PHONY: ci-held-owner-packet check-ci-held-owner-packet ci-held-owner-packet-status ci-held-owner-packet-observe
ci-held-owner-packet:  ## Offline: rewrite docs/observations/held-run-owner-packet/packet.json and docs/CI-HELD-RUN-OWNER-PACKET.md: whether the held run's evidence is whole (held.json, the run record, the archive, the artifact receipt) and what the unchanged gate does after each disposition (retain, release, withdraw), rehearsed on a scratch copy. Decides nothing and moves no report.
	python3 scripts/ci_held_owner_packet.py --write

check-ci-held-owner-packet:  ## Offline: the two files are what `make ci-held-owner-packet` writes now, every completeness check holds, the run record still lists the held run and docs/archive/ is at most one wave behind; ends with NOT DECIDED while a run is held. Not a prerequisite of validate: tests/test_ci_held_owner_packet.py holds the same inside `make test`.
	python3 scripts/ci_held_owner_packet.py --check

ci-held-owner-packet-status:  ## Offline, writes nothing: what moves with every integration and is stored nowhere: the held run's place in docs/CI-RUNS.json, the archived reports that name it, how far docs/archive/ is behind the newest integration and the command that closes it, and which scratch logs the newest wave's reports cite are archived.
	python3 scripts/ci_held_owner_packet.py --status

ci-held-owner-packet-observe:  ## NETWORK, read-only GETs: fetch each held run's ci-provenance artifact from GitHub and write docs/observations/held-run-owner-packet/artifact-receipt.json (the zip's digest and each file's; the zip is not kept). A download needs GITHUB_TOKEN; it is sent only to api.github.com and never written. Then `make ci-held-owner-packet`.
	python3 scripts/ci_held_owner_packet.py --observe-artifacts

.PHONY: ci-held-owner-packet-rehearse
ci-held-owner-packet-rehearse:  ## Offline, minutes, needs a clean tree: apply each disposition with git in its own clone of HEAD and write docs/observations/held-run-owner-packet/history-rehearsal.json (the paths git reports changed, and four committed gates' exit codes after the step, after the generated records are rewritten, and after the packet-removal completion step when nothing is held). Moves nothing in this tree and chooses nothing. Then `make ci-held-owner-packet`.
	python3 scripts/ci_held_owner_packet.py --rehearse-in-history

BRANCH ?= $(shell git rev-parse --abbrev-ref HEAD)
CONTAINED_IN ?= $(BRANCH)
ALSO ?=
HEAD_SHA ?=
RUNS ?= 5
ci-runs:  ## NETWORK, read-only: record which runs of the validation workflow GitHub has for BRANCH in docs/CI-RUNS.{json,md} (D110). The branches the committed record names are carried forward, never fewer runs per branch than it had, and a run committed evidence is filed under is never dropped (D229). Not part of validate.
	python3 scripts/observe_ci_runs.py --branch "$(BRANCH)"

ci-runs-all:  ## NETWORK, read-only: as ci-runs, plus every remote branch's head: its run, the steps a failed run failed at, and whether the head is an ancestor of CONTAINED_IN (D126, D131). ALSO="b1 b2" lists the runs of further branches the committed record does not already name — every branch it names is carried forward whether or not it is asked for, never fewer runs per branch than it had, and a run committed evidence is filed under (a held run among them) refuses the write rather than drop (D140, D229). HEAD_SHA="sha ..." reads exact commits under named_heads, for settling closed heads after their branch moves or is deleted (D224). RUNS=n records each named branch's n newest runs and not 5, and never fewer than the record had (D153, D229). Not part of validate.
	python3 scripts/observe_ci_runs.py --branch "$(BRANCH)" $(foreach b,$(ALSO),--branch "$(b)") $(foreach s,$(HEAD_SHA),--head-sha "$(s)") $(if $(filter-out 5,$(RUNS)),--runs $(RUNS)) --all-branches --contained-in "$(CONTAINED_IN)"

ci-runs-status:  ## Offline (D140): write into docs/HANDOFF.md which branch head docs/CI-RUNS.md was taken for and whether a merge commit lies between it and HEAD. Run after a merge, and after ci-runs-all.
	python3 scripts/ci_runs_status.py --write

check-ci-runs-status:  ## Offline, in validate (D140): docs/HANDOFF.md says of the CI run record what the history supports. A record behind an integration passes; a handoff that does not say it is behind fails.
	python3 scripts/ci_runs_status.py --check

WAIT ?= 0
ALLOW_LEDGER_BEHIND ?=
ci-record-close:  ## NETWORK, read-only, and two local commits; pushes nothing. On the pushed head of BRANCH whose run concluded success in every job: retake docs/CI-RUNS.{json,md} for it (the branches the record names plus ALSO, never fewer RUNS than it had, and every closed head still owed by exact commit SHA), rewrite the handoff's status block, commit those three files, then retake the paper stamp and commit it alone. A run GitHub's filtered listings do not show yet is read from the unfiltered listing and its own URL (D178). Refuses with nothing written when the head is not the pushed one, its run is absent, unfinished (WAIT=minutes polls) or not green, or the retake would drop a run committed reports are filed under. Also refuses when the retake lists a red run docs/CI-RED-HISTORY.json lacks: run `make ci-red-history-observe` and commit before the push that is closed (D198; ALLOW_LEDGER_BEHIND=1 goes on and says the ledger is behind). Run by the integration on its final head, not on a worker branch.
	python3 scripts/ci_record_close.py --close --wait $(WAIT) $(foreach b,$(ALSO),--also "$(b)") $(if $(filter-out 5,$(RUNS)),--runs $(RUNS)) $(if $(ALLOW_LEDGER_BEHIND),--allow-ledger-behind)

check-ci-record-close:  ## Offline, strict, NOT in validate: the record names a head with a green run in every job, no merge lies between that head and HEAD, and the tree at HEAD is that head's apart from the record, the handoff's status block and the paper stamp's revision line. Fails on a stale record even when the handoff says it is stale. The gate for a final head; the first push of an integrated head cannot pass it (D139, D140).
	python3 scripts/ci_record_close.py --check

.PHONY: evidence-archive-settle ci-record-previous-close

ci-record-previous-close:  ## Offline: which commit the close before this one left as the head (the commits after the recorded head that changed the record alone), and whether the committed record lists a run of it. The next `make ci-record-close` must find that run in its retake and writes how it ended under `previous_close`, with the date the head was committed and the date it was observed, or refuses; `make check-ci-record-close` rederives the account and fails when it was edited or is absent.
	python3 scripts/ci_record_close.py --previous-close

evidence-archive-settle:  ## Offline: record every pairing of scripts/settlement_plans/wave-$(WAVE).json (or PLAN=<file>), or none. `make evidence-archive-settle WAVE=8`, after evidence-archive-close: an item names a report of the wave by its role, quotes it, and names a run id or the wave's other report with a quotation; the whole plan is held to the archive's rules before anything is written, and what is already recorded is skipped. Each pairing keeps the commit and time it was recorded at.
	python3 scripts/settlement_plan.py --plan $(or $(PLAN),scripts/settlement_plans/wave-$(WAVE).json)

.PHONY: ci-red-history check-ci-red-history ci-red-history-reproduce ci-red-history-observe ci-red-history-plan ci-red-history-chronology ci-red-history-dry-run

ci-red-history-observe:  ## NETWORK, read-only (D198): read every run of the workflow GitHub lists, page by page until its count is met, and add to docs/CI-RED-HISTORY.json every finished run that did not conclude success on a commit of this history, whichever branch it was pushed to; append what was read (when, at which commit, how many, which were unfinished) and rewrite the page. Writes nothing when the listing was not read to its end. Commits nothing: commit the two files alone, BEFORE the push that is meant to be closed, so the closed head carries its predecessors' red runs.
	python3 scripts/ci_red_history.py --observe

ci-red-history-dry-run:  ## NETWORK, read-only (D215): the reading `make ci-red-history-observe` would make, written to OUT (default docs/ci-red/ASKED-AGAIN-DRY-RUN.json) and not into the ledger or its page. It asks how every earlier attempt ended of each finished run on this history listed as success under a second or later attempt, and says of each committed observation that read latest attempts only how many of the runs it read are listed now and how each of them under a later attempt stood when it was taken. Not an observation: nothing a check rests on changes.
	python3 scripts/ci_red_history.py --observe --dry-run --out "$(or $(OUT),docs/ci-red/ASKED-AGAIN-DRY-RUN.json)"

ci-red-history-plan:  ## Offline: how far the ledger can be known to reach at HEAD (the nearest observation and the commits after it), and the commands to run next, in order.
	python3 scripts/ci_red_history.py --plan

ci-red-history-chronology:  ## Offline, writes nothing (D214): the runs the ledger holds for BRANCH, oldest first: each with its attempt and any other attempt beside it, the commit it ran on, whether the head before it is an ancestor and how many commits lie between, and what the observations list of the branch since their predecessors, `success` and not. Says NO GREEN RUN when no observation lists a green run of the branch. The ledger holds when a run was created and not when it ended.
	python3 scripts/ci_red_history.py --chronology "$(BRANCH)"

ci-red-history:  ## Offline: copy every finished run of docs/CI-RUNS.json that did not conclude success into the ledger docs/CI-RED-HISTORY.json, where a later retake of the run record cannot drop it, and rewrite docs/CI-RED-HISTORY.md. Adds, never changes or removes. Run by an integration before `make privacy-record-absence`, on a run record retaken (`make ci-runs-all`) after every pushed head's run has finished: the ledger is not a file a close writes, so after `make ci-record-close` it cannot change (`make check-close-chain`, docs/CLOSE-CHAIN.md).
	python3 scripts/ci_red_history.py --update

STRICT ?=
check-ci-red-history:  ## Offline, NOT a prerequisite of validate; its test in `make test` runs the same check. The page is the rendering of the ledger and says the history is not a chain of green commits; no run or commit that a committed version of the ledger held is gone or changed; a gate-red commit's quoted disclosure is in its decision entry and names the commit. STRICT=1 also fails when the run record lists a red run the ledger lacks, and when the ledger cannot be said to reach HEAD (D198): no observation was taken at an ancestor, a run was unfinished when it was taken, or a commit after it changes more than the record of runs. It never says HEAD's own run is known; it names the commits it cannot speak for.
	python3 scripts/ci_red_history.py --check $(if $(STRICT),--strict)

ci-red-history-reproduce:  ## Offline, a few minutes: check out COMMIT (a gate-red commit the ledger lists) and the commit that fixed it in two scratch worktrees, run the gate's recorded command in each, and write both exit codes and the last lines into the ledger and the page, whatever they are.
	python3 scripts/ci_red_history.py --reproduce "$(COMMIT)"

.PHONY: check-close-chain close-chain-status close-chain-impact close-chain-page
# The whole close as one order (docs/CLOSE-CHAIN.md, scripts/close_chain.py). None is a prerequisite
# of validate: tests/test_close_chain.py holds the tables, the page and the refused orders inside `make test`.
check-close-chain:  ## Offline, pure, writes nothing: the close order (waiver records, snapshots, run record, red ledger, absence record, stamp, close) has no phase that undoes an earlier one, every refused order is refused for its reason, and docs/CLOSE-CHAIN.md is the rendering of the tables.
	python3 scripts/close_chain.py check

close-chain-status:  ## Offline, writes nothing, under a minute: every record of the close held to this checkout by its own gate, whether the red ledger can be the one a closed head carries, and the next phase with its command. Exit 0 when every record stands.
	python3 scripts/close_chain.py status

close-chain-impact:  ## Offline, writes nothing: which records the commits since SINCE=<rev> (or PATHS="a b") make stale, and the phases to run again, in order. Paths, not bytes: a hit may be a false alarm, a miss is not expected.
	python3 scripts/close_chain.py impact $(if $(SINCE),--since $(SINCE),) $(PATHS)

close-chain-page:  ## Offline: rewrite docs/CLOSE-CHAIN.md from the tables.
	python3 scripts/close_chain.py render --write

.PHONY: check-close-restart close-restart-rehearsal close-restart-page check-close-endgame close-endgame-rehearsal close-endgame-page
# Restarting an interrupted close (docs/CLOSE-RESTART.md, scripts/close_restart.py). None is a
# prerequisite of validate: tests/test_close_restart.py holds the rules, the page and the scratch rehearsal inside `make test`.
check-close-restart:  ## Offline, pure, writes nothing: the restart decision rules fire their controls and docs/CLOSE-RESTART.md is the rendering.
	python3 scripts/close_restart.py check

close-restart-rehearsal:  ## Offline, scratch git only: rehearse refusal of the w15-shaped red continuation, a content repair, and a wide restart through three synthetic pushes.
	python3 scripts/close_restart.py rehearse

close-restart-page:  ## Offline: rewrite docs/CLOSE-RESTART.md from the restart tables and the frozen locks.
	python3 scripts/close_restart.py render --write

check-close-endgame:  ## Offline, pure, writes nothing: the post-red close endgame keeps the exact run-record/red-ledger/privacy/stamp/push order, refuses the retired completed-only poller, admits only completed+success at the candidate gate, and docs/CLOSE-ENDGAME.md is current.
	python3 scripts/close_endgame.py check

close-endgame-rehearsal:  ## Offline, scratch git only: rehearse a red candidate repaired forward to a synthetic green close. No real close command, make target, network operation or hosted run.
	python3 scripts/close_endgame.py rehearse

close-endgame-page:  ## Offline: rewrite docs/CLOSE-ENDGAME.md from the endgame tables.
	python3 scripts/close_endgame.py render --write

.PHONY: check-close-integration-checklist close-integration-checklist
# The consolidated endgame dependency graph as a walkable integration checklist
# (docs/observations/close-integration-checklist/, scripts/close_integration_checklist.py). Not a
# prerequisite of validate: tests/test_close_integration_checklist.py holds the artifacts and the
# mutation-tested ordering invariants inside `make test`.
check-close-integration-checklist:  ## Offline, pure, writes nothing: the composed wide close order keeps every red-ledger and no-green-before-success invariant, the green gate admits exactly completed+success, and both committed checklist artifacts are the current rendering.
	python3 scripts/close_integration_checklist.py check

close-integration-checklist:  ## Offline: rewrite the close integration checklist artifacts from the composed close order.
	python3 scripts/close_integration_checklist.py render --write

.PHONY: check-close-runs close-runs-witness close-runs-page close-runs-preclose close-runs-settlement-plan close-head-settlement-rehearsal
# The hosted runs of a close as events in its order (docs/CLOSE-RUNS.md, scripts/close_runs.py). None is a
# prerequisite of validate: tests/test_close_runs.py holds the model, the page and the refused orders inside `make test`.
check-close-runs:  ## Offline, pure, writes nothing: the close order with its hosted runs (a push starts one, it ends later) is accepted with no, one and two red candidates, every order that has a commit hold its own run or closes on an unledgered or unfinished run is refused for its reason, and docs/CLOSE-RUNS.md is the rendering.
	python3 scripts/close_runs.py check

close-runs-witness:  ## Offline, writes nothing, under a minute: every close in this history by its shape, the pushed heads before each candidate with how their runs ended and what each head was in the order, and whether a committed record lists the closed head's run (SETTLED) or none can yet (OWED). Exit 1 on a close or a whole listing made after a closed head whose run is in no record. SETTLED=1 also fails while a run is owed: for the ledger phase of the next close, not for a closed head. ALL=1 lists the heads of merged branches.
	python3 scripts/close_runs.py witness $(if $(SETTLED),--settled) $(if $(ALL),--all)

close-runs-preclose:  ## Offline, writes nothing, under a minute: the phase `close-runs-settled` of docs/CLOSE-CHAIN.md, run after `make ci-red-history` and before `make privacy-record-absence`. Exit 1 on any finding of the witness, while a head an earlier close left has no finished run in a committed record, while a run a record lists on a commit since the last close is unfinished, or when a red one is not in the ledger at HEAD. CANDIDATE=1 asks it of a candidate (also: the stamp alone on the absence record alone); `make ci-record-close` asks that itself, with its reading of GitHub. Never asks HEAD for its own run.
	python3 scripts/close_runs.py preclose $(if $(CANDIDATE),--candidate)

close-runs-settlement-plan:  ## Offline, writes nothing: derive every closed head whose run is still OWED and print the exact HEAD_SHA values the next honest run-record retake must read. No run id is typed or inferred here; a missing or unfinished run remains a refusal.
	python3 scripts/close_runs.py settlement-plan

close-head-settlement-rehearsal:  ## Offline, seconds, writes nothing here: rehearse two successive closes in scratch repositories with scripted GitHub answers; an owed closed head is asked for by exact SHA, a missing or unfinished answer is refused, a finished answer settles only from a descendant commit, and the newest closed head remains OWED.
	python3 scripts/close_head_settlement_rehearsal.py

.PHONY: red-run-evidence-rehearsal check-red-run-evidence-rehearsal
red-run-evidence-rehearsal:  ## Offline, seconds: rewrite docs/RED-RUN-47548913490-EVIDENCE-REHEARSAL.{json,md} from the committed API/verifier excerpt. Scratch only; never writes docs/CI-RUNS.* or docs/CI-RED-HISTORY.*.
	python3 scripts/red_run_evidence_rehearsal.py --write

check-red-run-evidence-rehearsal:  ## Offline, seconds: the red-run evidence rehearsal packet is a fresh deterministic scratch rehearsal. Also held by tests/test_red_run_evidence_rehearsal.py inside make test.
	python3 scripts/red_run_evidence_rehearsal.py --check

.PHONY: w16-red-runs-evidence-rehearsal check-w16-red-runs-evidence-rehearsal
w16-red-runs-evidence-rehearsal:  ## Offline, seconds: rewrite docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.{json,md} from the committed API/verifier excerpt. Scratch only; never writes docs/CI-RUNS.* or docs/CI-RED-HISTORY.*.
	python3 scripts/w16_red_runs_evidence_rehearsal.py --write

check-w16-red-runs-evidence-rehearsal:  ## Offline, seconds: the wave-16 red-runs evidence rehearsal packet is a fresh deterministic scratch rehearsal. Also held by tests/test_w16_red_runs_evidence_rehearsal.py inside make test.
	python3 scripts/w16_red_runs_evidence_rehearsal.py --check

.PHONY: w17-red-run-ledgering-rehearsal check-w17-red-run-ledgering-rehearsal
w17-red-run-ledgering-rehearsal:  ## Offline, seconds: rewrite docs/observations/red-runs-wave17/rehearsal.{json,md} from the committed API/verifier excerpts. Scratch only; never writes docs/CI-RUNS.* or docs/CI-RED-HISTORY.*.
	python3 scripts/w17_red_run_ledgering_rehearsal.py --write

check-w17-red-run-ledgering-rehearsal:  ## Offline, seconds: the five-run red-ledgering rehearsal packet is a fresh deterministic scratch rehearsal. Also held by tests/test_w17_red_run_ledgering_rehearsal.py inside make test.
	python3 scripts/w17_red_run_ledgering_rehearsal.py --check

.PHONY: close-verifier-adversarial-audit check-close-verifier-adversarial-audit
close-verifier-adversarial-audit:  ## Offline, seconds: regenerate the nested adversarial audit packet twice and refuse unless the second write moves no byte. Procedural evidence only; decides and ledgers nothing.
	python3 scripts/close_verifier_adversarial_audit.py --write

check-close-verifier-adversarial-audit:  ## Offline, seconds: the adversarial close-evidence audit packet is current. Also held by tests/test_close_verifier_adversarial_audit.py inside make test.
	python3 scripts/close_verifier_adversarial_audit.py --check

.PHONY: w20-integration-audit check-w20-integration-audit
w20-integration-audit:  ## Offline, seconds: regenerate the hostile wave-20 integration audit twice and refuse unless the second write moves no byte. Procedural evidence only; decides, archives and ledgers nothing.
	python3 scripts/w20_integration_audit.py --write

check-w20-integration-audit:  ## Offline, seconds: the hostile wave-20 integration audit is current. Also held by tests/test_w20_integration_audit.py inside make test.
	python3 scripts/w20_integration_audit.py --check

.PHONY: w21-integration-audit check-w21-integration-audit
w21-integration-audit:  ## Offline, seconds: regenerate the hostile wave-21 integration audit twice and refuse unless the second write moves no byte. Procedural evidence only; decides, archives, ledgers and closes nothing.
	python3 scripts/w21_integration_audit.py --write

check-w21-integration-audit:  ## Offline, seconds: the hostile wave-21 integration audit is current. Also held by tests/test_w21_integration_audit.py inside make test.
	python3 scripts/w21_integration_audit.py --check

.PHONY: w23-verifier-integration-audit check-w23-verifier-integration-audit
w23-verifier-integration-audit:  ## Offline, seconds: regenerate the hostile wave-23 integration/verifier audit twice and refuse unless the second write moves no byte. Procedural evidence only; decides, archives, ledgers and closes nothing.
	python3 scripts/w23_verifier_integration_audit.py --write

check-w23-verifier-integration-audit:  ## Offline, seconds: the hostile wave-23 integration/verifier audit is current. Also held by tests/test_w23_verifier_integration_audit.py inside make test.
	python3 scripts/w23_verifier_integration_audit.py --check

.PHONY: w24-verifier-integration-audit check-w24-verifier-integration-audit
w24-verifier-integration-audit:  ## Offline, seconds: regenerate the hostile wave-24 integration/verifier audit twice and refuse unless the second write moves no byte. Procedural evidence only; decides, archives, ledgers and closes nothing.
	python3 scripts/w24_verifier_integration_audit.py --write

check-w24-verifier-integration-audit:  ## Offline, seconds: the hostile wave-24 integration/verifier audit is current. Also held by tests/test_w24_verifier_integration_audit.py inside make test.
	python3 scripts/w24_verifier_integration_audit.py --check

.PHONY: w25-verifier-integration-audit check-w25-verifier-integration-audit
w25-verifier-integration-audit:  ## Offline, seconds: regenerate the hostile wave-25 integration/verifier audit twice and refuse unless the second write moves no byte. Procedural evidence only; decides, archives, ledgers, rehearses and closes nothing.
	python3 scripts/w25_verifier_integration_audit.py --write

check-w25-verifier-integration-audit:  ## Offline, seconds: the hostile wave-25 integration/verifier audit is current. Also held by tests/test_w25_verifier_integration_audit.py inside make test.
	python3 scripts/w25_verifier_integration_audit.py --check

close-runs-page:  ## Offline: rewrite docs/CLOSE-RUNS.md from the tables.
	python3 scripts/close_runs.py render --write

.PHONY: close-automation-plan close-automation-snapshots close-automation-phase10 close-automation-close
.PHONY: close-push-check
close-push-check:  ## Offline, writes nothing: admit PUSH=push-1, push-2 or push-3 only when every generated close record that push carries is current. The candidate/closed admissions include the post-snapshot owner dossier and availability snapshot.
	python3 scripts/close_chain.py push-check "$(PUSH)"

.PHONY: close-automation-plan close-automation-phase10 close-automation-close
# The resumable operational controller for the close (scripts/close_automation.py, D233). It is not
# a gate and does not replace one: the same make targets write and check the records. Its extra rule
# is that completed is not success; a candidate is closed only when its newest run is completed with
# conclusion success. A red candidate is pushed history, ledgered and repaired forward, never closed.
close-automation-plan:  ## Offline, writes nothing: print the exact forward recovery order after a red candidate. WIDE=1 prints the whole-order restart for a fix that moves validate-held records.
	python3 scripts/close_automation.py recovery-plan $(if $(WIDE),--wide-fix,)

close-automation-snapshots:  ## NETWORK, read-only git/Hub/Zenodo probes plus one local commit: phase 9 as one resumable operation. Both snapshots are taken on the pushed head, checked against the built Space before commit, committed as exactly their four files, and checked again after it. Uploads nothing. RESUME=1 restores only an interrupted step's declared files.
	python3 scripts/close_automation.py run-snapshots --branch "$(BRANCH)" --remote "$(or $(REMOTE),origin)" $(if $(RESUME),--resume,)

close-automation-phase10:  ## NETWORK, read-only GitHub plus local commits and one push: wait for the pushed snapshot head's run to finish (red is recorded, not called success), then run phases 10-15 with resumable state under .git. RESUME=1 restores only an interrupted step's declared generated files.
	python3 scripts/close_automation.py run-phase10 --branch "$(BRANCH)" --remote "$(or $(REMOTE),origin)" --timeout-minutes "$(or $(WAIT),180)" $(if $(RESUME),--resume,) $(if $(WIDE),--wide-restart,)

close-automation-close:  ## NETWORK, read-only GitHub plus local close commits and one push: close phases 16-19 only if the pushed candidate's newest run is completed with conclusion success; a red candidate exits 3 and prints the forward recovery order. RESUME=1 resumes an interrupted step conservatively.
	python3 scripts/close_automation.py close-candidate --branch "$(BRANCH)" --remote "$(or $(REMOTE),origin)" --timeout-minutes "$(or $(WAIT),180)" $(if $(RESUME),--resume,)

ci-record-close-plan:  ## Offline: where the run record stands for this head, and what ci-record-close would observe and commit.
	python3 scripts/ci_record_close.py

check-evidence-archive:  ## Offline, in validate (D151): every report archived under docs/archive/objects/ is named by the SHA-256 of its bytes, is about a commit of this history, and has an archived observation of every workflow run it names; docs/archive/README.md is the rendering of the manifest. Rule 11: the tree of wave N's integration (read from docs/CI-RUNS.json, the workflow's branch or the checkout) holds the closed record of every wave from 5 to N-1, so an integration cannot close on an unarchived predecessor.
	python3 scripts/evidence_archive.py --check

.PHONY: check-evidence-path-portability evidence-path-portability
check-evidence-path-portability:  ## Offline, in validate (D339): generated portable successor references are current; the newest archived wave has no unresolved scratch citation, and every validation-log artifact listed by an archived run observation has been cascaded byte-for-byte into the archive.
	python3 scripts/evidence_path_portability.py --check

evidence-path-portability:  ## Offline: regenerate docs/observations/evidence-path-portability/cascade.{json,md}; never edits historical report bytes or archive objects.
	python3 scripts/evidence_path_portability.py --write

evidence-archive-index:  ## Offline (D151): rewrite docs/archive/README.md from docs/archive/MANIFEST.json and the objects. Archiving a report and observing a run (network, read-only) are `python3 scripts/evidence_archive.py add|observe-run`; see its docstring.
	python3 scripts/evidence_archive.py --render

evidence-archive-wave:  ## NETWORK, read-only GETs (D159): archive one wave's reports and observe every run an archived report names and the archive lacks. `make evidence-archive-wave WAVE=6 BRANCH=<integrated branch> COMMIT=<full id> INTEGRATION=<path> VERIFIER=<path> [LOG_LINES='<regex>']`. Repeatable: skips what is held, writes nothing for an unfinished run, exits non-zero naming what is missing. A failed job's log needs GITHUB_TOKEN.
	python3 scripts/evidence_archive.py archive-wave --wave $(WAVE) --describes-branch $(BRANCH) --describes-commit $(COMMIT) $(if $(INTEGRATION),--integration $(INTEGRATION)) $(if $(VERIFIER),--verifier $(VERIFIER)) $(if $(LOG_LINES),--log-lines '$(LOG_LINES)')

evidence-archive-close:  ## NETWORK, read-only GETs: close a wave in one command. `make evidence-archive-close WAVE=8 REPORTS=<dir holding vernier-integration.md and vernier-verifier.md>`; the branch and the commit are derived (override with ABOUT_BRANCH=, ABOUT_COMMIT=; not BRANCH, which this Makefile defaults to the checked-out branch). Archives, observes, rewrites the handoff block, exits non-zero while the wave is open. Repeatable.
	python3 scripts/evidence_archive.py close-wave --wave $(WAVE) $(if $(REPORTS),--reports-dir $(REPORTS)) $(if $(INTEGRATION),--integration $(INTEGRATION)) $(if $(VERIFIER),--verifier $(VERIFIER)) $(if $(ABOUT_BRANCH),--describes-branch $(ABOUT_BRANCH)) $(if $(ABOUT_COMMIT),--describes-commit $(ABOUT_COMMIT)) $(if $(LOG_LINES),--log-lines '$(LOG_LINES)')

evidence-archive-cite:  ## Offline: archive one file a report cites (a log in its author's work directory), byte for byte, filed under that report. `make evidence-archive-cite FILE=<path> BY=<report object or digest prefix> [AS='<the report's words for it>']`. The gate holds the words to one line of the report (rule 10).
	python3 scripts/evidence_archive.py add-cited --file $(FILE) --cited-by $(BY) $(if $(AS),--cited-as '$(AS)')

.PHONY: evidence-archive-observe-validation-log
evidence-archive-observe-validation-log:  ## NETWORK, read-only GETs (rule 15): archive the exact validation-log artifact zip of one finished run. `make evidence-archive-observe-validation-log RUN=<run id>`; a download needs GITHUB_TOKEN. Refuses an unfinished run, a missing or ambiguous artifact, a changed zip, a noncanonical log and any head/command/step mismatch; writes nothing then.
	python3 scripts/evidence_archive.py observe-validation-log $(RUN)

.PHONY: evidence-archive-cascade-validation-logs
evidence-archive-cascade-validation-logs:  ## NETWORK, read-only GETs (D339): archive every validation-log artifact zip already listed by committed run observations. Repeatable; `RUN=<id>` may be repeated as `RUNS='<id> <id>'` for explicit runs whose run observation is not archived yet. Writes only rule-15 served zips; a refusal leaves earlier evidence untouched.
	python3 scripts/evidence_archive.py cascade-validation-logs $(foreach run,$(RUNS) $(RUN),--run $(run))

.PHONY: evidence-archive-not-held evidence-archive-citations
evidence-archive-not-held:  ## Offline: record that a file or directory a report cites is not in the archive. `make evidence-archive-not-held BY=<report object or digest prefix> AS='<the report's words for it>' REASON=<removed|too-large|not-a-kind>`. The gate holds the words to one line of the report and the reason to a fixed list (rule 13); it is a statement of absence, not evidence of what the file held.
	python3 scripts/evidence_archive.py declare-not-held --cited-by $(BY) --cited-as '$(AS)' --reason $(REASON)

evidence-archive-citations:  ## Offline, writes nothing: every scratch file or work directory the newest wave's reports name in backticks (WAVE=<n> for another), and whether the archive holds it, declares it not held, or neither (exit 1). Read from spelling, so not a gate of validate.
	python3 scripts/evidence_archive.py citations $(if $(WAVE),--wave $(WAVE))

evidence-archive-status:  ## Offline: rewrite the block of docs/HANDOFF.md that says which wave the archive holds last, how the runs on its commit ended, and whether an integration has been merged since. `make check-evidence-archive` holds it.
	python3 scripts/evidence_archive.py status --write

evidence-archive-pending:  ## Offline (D159): runs an archived report names with no observation (exit 1), and waves archived under one role only (printed).
	python3 scripts/evidence_archive.py pending

# Commits a worker pushed after the commit an integration merged (D152). Not part of validate,
# for the reason the waiver targets are not: what it reads is the set of commits a clone holds.
# The page's agreement with its record and the record's invariants are in the test suite.
check-branch-reconcile:  ## Offline, writes nothing (D152): recompute every record under docs/observations/branch-reconcile/ from its three commits. Says so, and passes, when a clone lacks them; REQUIRE=1 fails instead.
	python3 scripts/reconcile_worker_branch.py check $(if $(REQUIRE),--require-commits,)

release-hygiene:  ## Nothing oversized, ignored-but-tracked, credential-named or image-bearing is tracked or staged under hf/ or space/dist/. The only zip exception is the narrow rule-15 hosted-validation-log evidence shape (D252).
	python3 scripts/check_release_hygiene.py

check-deterministic:  ## Regenerate every deterministic artifact and compare with the committed bytes (tree restored afterwards). SLOW=1 adds the network half: the DINOv2 re-extraction, compared numerically (D127).
	python3 scripts/check_deterministic_artifacts.py $(if $(SLOW),--slow,)

freeze-dinov2-features:  ## Network. Rewrite data/dinov2_features_frozen.json from a fresh extraction; refused unless it reproduces the committed predictions exactly (D127). Re-pin the digest it prints by hand.
	python3 scripts/check_dinov2_reextraction.py --freeze

ci-provenance:  ## Print the provenance record CI uploads: commit, interpreter, locked versions, artifact digests.
	python3 scripts/ci_provenance.py

integration-report-wording:  ## Offline, writes nothing, not in validate (D262): self-test the hosted-run report-precision control and print generated wording; FILE=<report> lints that outside report instead.
	python3 scripts/integration_report_wording.py --self-test
	python3 scripts/integration_report_wording.py $(if $(FILE),--lint-report "$(FILE)",--summary)

integration-composition-report:  ## Offline, clone-local, writes nothing, not in validate (D278): self-test the decision-mapping control, check the wave-19 correction artifact, and print its generated block.
	python3 scripts/integration_composition_report.py --self-test
	python3 scripts/integration_composition_report.py --check-wave19-artifact
	python3 scripts/integration_composition_report.py --base aabe389e4964d91ab38764eb3cf306085f792b4f --head 7f300c3aa5ced6d8d917c6a1b2703bdc34909585 --wave 19 --integration-entry D271 --emit-block

integration-report-finalization:  ## Offline, clone-local, writes nothing, not in validate (D288, D296, D301): check the wave-20, wave-21 and wave-22 machine-final integration-report replacements against committed exact evidence.
	python3 scripts/decision_date_provenance.py --check-artifact
	python3 scripts/integration_report_finalization.py --check-final
	python3 scripts/w21_integration_report_finalization.py --check-final
	python3 scripts/w22_integration_report_finalization.py --check-final

focused-pytest-command-manifest:  ## Offline, writes docs/observations/focused-pytest-commands/manifest.{json,md}: exact executable commands for named focused pytest batches, with unreconstructable historical totals left explicit.
	python3 scripts/focused_pytest_command_manifest.py --write

check-focused-pytest-command-manifest:  ## Offline, in validate: the focused pytest command manifest is exactly what its machine generator writes; no 157/298-passed historical selection is invented.
	python3 scripts/focused_pytest_command_manifest.py --check

replay-scope-provenance:  ## Offline, writes docs/observations/replay-scope-provenance/scope.{json,md}: machine-pin the heavyweight replay exclusions of the plain deterministic pass (wave-25 verifier N3/N5). Refuses to write if the exclusions are not honestly carried.
	python3 scripts/replay_scope_provenance.py --write

check-replay-scope-provenance:  ## Offline, in validate: the pinned heavyweight-replay scope is what the live gate and prose give now; tests/test_replay_scope_provenance.py also holds it inside `make test`. A deleted, moved or weakened heavyweight exclusion fails the offline gates.
	python3 scripts/replay_scope_provenance.py --check

clone-mirror-provenance:  ## Offline, clone-local, writes nothing, not in validate (D262): self-test the clone/mirror provenance control, print clone hygiene findings, and print report-safe wording; FILE=<report> also lints that outside report. For exact refs use scripts/clone_mirror_provenance.py --compare directly. Independent verifier clones can add REQUIRE_SELF_CONTAINED=1.
	python3 scripts/clone_mirror_provenance.py --self-test
	python3 scripts/clone_mirror_provenance.py --check $(if $(REQUIRE_SELF_CONTAINED),--require-self-contained,)
	python3 scripts/clone_mirror_provenance.py --summary
	$(if $(FILE),python3 scripts/clone_mirror_provenance.py --lint-report "$(FILE)",@true)

install-hooks: ## Wire the fast gates (privacy, secrets, freeze, release hygiene) into git: .git/hooks/pre-commit -> scripts/pre-commit.
	@ln -sf ../../scripts/pre-commit .git/hooks/pre-commit
	@echo "installed: .git/hooks/pre-commit -> scripts/pre-commit"

# docs/PRIVACY-COMPARE.md: the privacy gate's content comparison runs only where docs/private/
# exists. These carry its result, and nothing private, to every other clone. `check-privacy-compare`
# also runs inside the test suite (tests/test_privacy_compare.py), so `make validate` refuses a
# canary or an invalid receipt without a new prerequisite.
.PHONY: privacy-plant privacy-attest check-privacy-compare privacy-compare-self-test privacy-scan-tree
privacy-plant:  ## Operator's machine only: write random canary tokens under docs/private/ (PER_FILE=1 appends one to every .md/.txt there). Refuses where docs/private/ is absent or not ignored.
	python3 scripts/privacy_compare.py plant $(if $(PER_FILE),--per-file,)

privacy-attest:  ## Operator's machine only: compare docs/private/ with every tracked file, release tree and reachable blob (whole lines and word runs); if nothing is found, write docs/PRIVACY-COMPARE.json for HEAD. Commit it alone.
	python3 scripts/privacy_compare.py attest

check-privacy-compare:  ## Any clone, writes nothing: refuse a canary in the tree, a release tree or history, and a receipt `attest` could not have written; print UNATTESTED, STALE or CURRENT. REQUIRE=1 fails unless CURRENT (before a publish).
	python3 scripts/privacy_compare.py check $(if $(REQUIRE),--require-current,)

privacy-compare-self-test:  ## Any clone: plant a synthetic leak four ways in a scratch repository and show each detector finding its own.
	python3 scripts/privacy_compare.py self-test

privacy-scan-tree:  ## Any machine, writes nothing: search DIR=<path> (a download of what was published; need not be a checkout) for canaries; where docs/private/ exists, compare its text with every file too.
	@test -n "$(DIR)" || { echo "usage: make privacy-scan-tree DIR=<path>" >&2; exit 2; }
	python3 scripts/privacy_compare.py scan-tree "$(DIR)"

# docs/PRIVACY-COMPARE.md, "Before the first receipt": what a machine without docs/private/ may
# record (that the comparison did NOT run there), and how a receipt taken on the operator's
# machine enters this tree. `check-privacy-receipt` also runs inside the test suite
# (tests/test_privacy_receipt.py). None of these reads a file under docs/private/.
.PHONY: privacy-record-absence privacy-import-receipt check-privacy-receipt privacy-receipt-controls privacy-close-plan privacy-close-attacks check-privacy-close-attacks
privacy-record-absence:  ## A machine WITHOUT docs/private/ only: run the gate, the canary search and the protocol's controls on a clean checkout and, if nothing is found, write docs/PRIVACY-ABSENCE.json for this commit. It records that no content comparison ran; it is not a receipt. Refuses where anything sits at docs/private.
	python3 scripts/privacy_receipt.py record-absence

privacy-import-receipt:  ## Any clone: hold RECEIPT=<file> (a receipt `make privacy-attest` wrote on the operator's machine) to this history and, if it holds, write it to docs/PRIVACY-COMPARE.json. Refuses an absence record, a receipt for a commit HEAD does not include, and one older than the receipt in the tree. DRY=1 writes nothing.
	@test -n "$(RECEIPT)" || { echo "usage: make privacy-import-receipt RECEIPT=<file> [DRY=1]" >&2; exit 2; }
	python3 scripts/privacy_receipt.py import "$(RECEIPT)" $(if $(DRY),--dry-run,)

check-privacy-receipt:  ## Any clone, writes nothing: `check-privacy-compare`, plus the absence record held to this history and whether it is of this tree or behind it (commits, merges, public paths and blobs since); print UNATTESTED, ABSENCE-RECORDED, STALE or CURRENT. REQUIRE=1 fails unless CURRENT, which an absence record never is. FRESH=1 (the close of an integration on a machine without docs/private/) fails when no receipt is in the tree and the record is absent or behind; it is still an absence record. CLOSE=1 (a closed head: after the stamp and `make ci-record-close`, beside `make check-ci-record-close`) fails unless the record, committed alone, is of this tree or behind it only by what a close writes (docs/CI-RUNS.{json,md}, the handoff's status block, the stamp's revision line; no merge since; each commit a step a close makes, docs/PRIVACY-CLOSE-ATTACKS.md), the clone holds no replace ref, grafts file or hidden index flag, and this run's gate and canary search over the tree, every reachable blob and every commit's message and identity find nothing. A receipt excuses FRESH=1 and CLOSE=1 only while CURRENT; a STALE one passes CLOSE=1 by the same residue rule or not at all, and both fail on a machine that holds docs/private without a CURRENT receipt, under a git environment variable that changes the history shown, or on a canary in a ref name, a path name or any commit or tag object. FRESH=1 holds only between the record's commit and the stamp; CLOSE=1 is the one a final head can meet (docs/PRIVACY-COMPARE.md, "The close order").
	python3 scripts/privacy_receipt.py status $(if $(REQUIRE),--require-current,) $(if $(FRESH),--require-absence-of-tree,) $(if $(CLOSE),--require-absence-of-close,)

privacy-close-plan:  ## Any clone, offline, writes nothing, searches nothing: whether the absence record is of this tree, behind it by close residue only, or behind (with each reason), and the next step of the close order. Exit 0 when a closed head could rest on the record as it stands.
	python3 scripts/privacy_receipt.py close-plan

privacy-close-attacks:  ## Any full clone, scratch repositories only: attack the close order (the residue rule, retakes after the record, the stamp, a canary where no blob is, git's environment, a machine that holds a docs/private, a receipt in the tree), under the rules of the eleventh and twelfth integrated heads and under this tree's, and write docs/PRIVACY-CLOSE-ATTACKS.{json,md}. The repository's docs/private/ is never read; a scratch one is empty or holds synthetic words.
	python3 scripts/privacy_close_attacks.py

check-privacy-close-attacks:  ## Any clone, writes nothing: rerun the attacks and compare with the committed report; fails if an attack does not end as it declares. Also held by tests/test_privacy_close_attacks.py.
	python3 scripts/privacy_close_attacks.py --check

.PHONY: privacy-close-order check-privacy-close-order privacy-close-order-standing
privacy-close-order:  ## Any full clone, scratch repositories only, about three minutes: rehearse the close order of the absence record and of a receipt against hosted runs that end red (a red head before the record, a red candidate left, repaired and repaired twice, a red head on the record of the close before, a receipt's red candidate, both statements on one head, and the orders that close on a head that is not a pushed green candidate), ask the rule of this tree at every commit, compare with the model, and write docs/PRIVACY-CLOSE-ORDER.{json,md}. The repository's docs/private/ is never read; the scratch machine that attests holds synthetic words. How a run ended is an event of the model, not a hosted run.
	python3 scripts/privacy_close_order.py

check-privacy-close-order:  ## Any full clone, writes nothing: rerun the rehearsals and compare with the committed report; fails if a rehearsal does not hold. Also held by tests/test_privacy_close_order_red.py.
	python3 scripts/privacy_close_order.py --check

privacy-close-order-standing:  ## Any full clone, offline, writes nothing: the position of this head in the close order from committed objects (no-statement, statement-taken, candidate, closing, closed-shape, residue-out-of-order, behind), how the committed run record and ledger say its run ended, what FRESH=1 and CLOSE=1 are expected to do here, and the next step. VERIFY=1 also asks both and exits 1 when one does not do what the order expects at this position (a refusal that is the order's exits 0). CLOSED=1 exits 1 unless the head has a close's shape; whether the candidate's run ended green is check-ci-record-close's to say.
	python3 scripts/privacy_close_order.py standing $(if $(VERIFY),--verify,) $(if $(CLOSED),--require-closed,)

.PHONY: privacy-comparison-path check-privacy-comparison-path
privacy-comparison-path:  ## Any clone, scratch repositories only: rehearse the first content-comparison path end to end with synthetic private sentences and canaries (operator attestation, courier import, operator push, object/transcript exposure scans, leak refusals, published-tree scans and the receipt-state document order) and write docs/PRIVACY-COMPARISON-PATH.{json,md}. The repository's docs/private/ is never read; raw command output and synthetic secrets are never written to the report.
	python3 scripts/privacy_comparison_path.py

check-privacy-comparison-path:  ## Any clone, writes nothing: rerun the comparison-path rehearsals in scratch repositories and compare with the committed report; fails if a boundary or refusal does not hold. Also held by tests/test_privacy_comparison_path.py.
	python3 scripts/privacy_comparison_path.py --check

privacy-receipt-controls:  ## Any clone: in scratch repositories, show each refusal of the protocol firing (absence where the directory exists, a receipt where it does not, an absence record offered as a receipt, a forged, foreign or older receipt; on a history with merges, a receipt or a record of a branch not merged, a record from before a merge where FRESH=1 asks, a receipt from before a merge where REQUIRE=1 asks, the other branch's receipt) next to the honest case; and the close order in a scratch clone with no private directory at all (a record behind by close residue passes CLOSE=1 and fails FRESH=1 and REQUIRE=1; a path no close writes, one added and removed, handoff prose, a second stamp line, a merge, an uncommitted edit, an untracked file, a record not committed alone and a canary in the run record are each refused; so are a residue path that is a link or not text, a run record that is not a JSON object, a second status block or revision line, a stamp that does not name the content commit or is committed with the run record, an empty commit, a replace ref, a hidden index flag and a canary in a commit message).
	python3 scripts/privacy_receipt.py controls
