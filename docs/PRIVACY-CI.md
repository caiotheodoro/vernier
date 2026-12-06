# Privacy, secrets, freeze, release hygiene and reproducibility gates

`AGENTS.md` rule 5 says `docs/private/` never leaves the machine, rule 1 says the
registrations are frozen, and rule 2 says a figure is whatever the pipeline writes. Each of
those was a convention with at most one narrow check behind it. This file says what now
enforces each, what each gate cannot see, and how CI runs them. Counts are not quoted here:
every gate prints its own when it runs.

No decision number is claimed for this change. It adds gates and changes no measurement, sample,
label, prompt, statistic or stopping rule; `docs/DECISIONS.md` is untouched so that the entry
can be numbered when the branch is integrated.

## What was there before

`make privacy-gate` asked one question: does `git add -A --dry-run` mention `docs/private`.
That is silent in four cases:

| case | why the old gate passed |
|---|---|
| the ignore rule is deleted on a machine with no `docs/private/` (CI, any fresh clone) | nothing to stage, so nothing mentioned |
| a private file is already tracked (`git add -f`) | a tracked, unmodified file is not in a dry-run add |
| a private file was committed and later removed | history is not consulted |
| private text is pasted into a public document | only paths are consulted |

`tests/test_privacy_ci_gates.py` reproduces each of the four in a scratch repository and
requires the new gate to fail on it.

There was no secret scan, no check that a frozen file was unchanged apart from
`docs/PREREG-V2.md`, no check that tracked or staged release files were free of frames, and no
check that a committed result file is what its generator writes (apart from
`data/cluster_posthoc.json`, D102 F4).

## The gates

All five are part of `make validate`. `make install-hooks` runs the first four before every
commit.

| target | script | fails when |
|---|---|---|
| `make privacy-gate` | `scripts/privacy_gate.py` | `docs/private/` is not ignored (probed by path, so the directory need not exist); a path under it is tracked, staged or stageable; any commit reachable from any ref touched it; a tracked symlink points into it; a line of a private file of 40 characters or more appears, case- and whitespace-insensitively, in a tracked file or under `hf/`, `space/dist/`, `space/public/`, `paper/generated/`, including the `validate.log` member of a one-member validation-log artifact zip; a release tree has a path component named `private` |
| `make secret-scan` | `scripts/secret_scan.py` | a tracked text file carries a provider token shape (private-key block, AWS, GitHub, Hugging Face, OpenAI/Anthropic, Google, Slack, Modal, Vercel), a URL with inline credentials, or a literal assigned to a `*TOKEN*`/`*SECRET*`/`*API_KEY*`/`*PASSWORD*` name. The `validate.log` member of a one-member validation-log artifact zip is scanned as nested text. `--history` scans every blob any ref reaches, with the same nested-member rule |
| `make check-frozen` | `scripts/check_frozen.py` | a file listed in `docs/FROZEN.sha256` differs from its digest or is gone; a tracked file matches a frozen pattern but has no line. `--base REF` also fails if `REF...HEAD` changed a frozen path that existed at `REF`, or removed or rewrote a manifest line |
| `make release-hygiene` | `scripts/check_release_hygiene.py` | a tracked file is ignored by `.gitignore`; is over 1 MiB and not in the allowlist; has a media, archive, weight, key or `.env` name outside the named exceptions; *is* an image, video or Parquet file by magic bytes whatever its name; or embeds a base64 image. A `*.zip` is still forbidden unless it is the narrow D252 evidence shape: a content-addressed `docs/archive/objects/` object named by its own digest, backed by exactly one rule-15 `hosted-validation-log-artifact` manifest entry, internally consistent under the evidence archive's checks, a simple contiguous stored-or-deflate one-member container with no comment, extra field, encryption, prepended or trailing bytes, member/central-directory padding or compressed-stream trailing data, and a text `validate.log` with no inlined image data. The same content checks run over `hf/` and `space/dist/` when they exist |
| `make check-deterministic` | `scripts/check_deterministic_artifacts.py` | a generator, run on the committed inputs, writes different bytes from the committed output, writes a file that is not committed, or stops writing one that is. The tree is restored afterwards. `SLOW=1` adds the H2 replays and, over the network, the DINOv2 re-extraction, which is compared numerically, not by bytes (D127). Two committed files are not regenerated and compared by bytes: `data/h6_a8_predictions.json` and `data/h6_all_labels_predictions.json` are replayed offline from the committed probe and features on every run, classes exactly and confidences within 1e-9 (D129) |
| `make check-deff-interval-freshness` | `scripts/deff_interval_freshness.py` | the generator of `data/deff_interval_calibration_posthoc.json`, a module of the repository it imports, a file it reads, or the file itself has not the SHA-256 that `docs/observations/deff-interval-calibration/receipt.json` recorded at the last full run, or there is no receipt. Nothing is simulated; the full run (`make deff-interval-calibration`, or `make check-deff-interval-full`, which writes nothing) is outside `validate` and is the only thing that clears it (D220) |
| `make check-registered-boundaries` | `scripts/check_registered_boundaries.py` | a registered result record or its evidence differs from `docs/REGISTERED-RECORDS.sha256`; a tracked file under `data/` is not classified as registered or post hoc; a post-hoc file does not label itself, or its copy of a registered verdict differs from the record; a verdict-shaped field is undeclared, or disagrees with the record without a decision acknowledging it; a script on a registered verdict's path names a post-hoc file; the card or the Space disagrees with the records (D121); a registered section of a record (H1, H1b, H3, H4, H5, the intra-rater gate, PPI prevalence, H7) differs from `docs/REGISTERED-SECTIONS.sha256`; a boolean a registered section states reappears elsewhere undeclared, or unequal, or disagreeing without a decision; a derived artifact carries a boolean under a name the gate has not been told about; a JSON surface (the card, the Space's data, `docs/*.json`) carries an undeclared or unequal verdict boolean, or any post-hoc diagnostic boolean; a reader-facing prose file says a hypothesis holds, or does not, against its record, in the gate's fixed phrasings (D132). With `--base`, as CI runs it: a locked file or a line of either lock changed since the base | a verdict stated as a string or a number rather than a boolean; prose that misreports a verdict in other words; whether a diagnostic is tagged with the right hypothesis |
| `make check-ci-observations` | `scripts/check_ci_observations.py` | a CI report committed under `docs/observations/ci-runs/` is of a run `docs/CI-RUNS.json` does not list, or names another run or commit than its directory's provenance record; an artifact digest in that record is not the path's at that commit (not checked without git history, and it says so); a predicted class changed in any report; a DINOv2 tolerance is under five or over ten times the largest difference any committed observation shows, or the replay bound is within four orders of a committed replay difference or two of a backbone drift (one rule, `scripts/dinov2_observations.py`, D141); two files under `docs/observations/` have the same bytes, or a run's uploaded report is filed outside its run directory (D131, D141); a run's reports held under `docs/observations/ci-runs-held/` fail any of those checks, leave a tolerance outside its band when counted, are not refused by the rule for the spread between machines (the one reason a report may be held), or sit beside a `held.json` that is not what the gate computes; it passes with a `NOT CLOSED` line while a run is held, and `make check-ci-observations-admit-held` fails (D164) |

`make ci-provenance` prints the record CI uploads: commit and tree hash, whether the clone was
shallow, paths that differ from `HEAD`, interpreter, the versions of the numeric libraries,
and the SHA-256 of every tracked artifact, frozen input, lockfile and workflow. It has no
timestamp, so two runs of one commit on one interpreter write the same bytes.

## History waivers and the branch that needs one

`scripts/secret_scan.py --history` reads every blob any ref reaches. One blob on
`hillclimb/w1/vernier-artifact-release` trips the private-key rule: a key header with no key
under it, in a test fixture (`docs/DECISIONS.md` D107, D109). `HISTORY_WAIVERS` holds one
entry for it. An entry names the full blob id, the rule, the line, the match digest and the
SHA-256 of the blob, and applies only when all agree. The scan prints every waiver it
applies. `python3 scripts/secret_scan.py --history --no-waivers` ignores the table.

The waiver goes away with the branch. Deleting it is the owner's step; nothing here does it.
`docs/HISTORY-WAIVER-CLEANUP.md` (D123) is generated by `scripts/history_waiver_cleanup.py`
and holds, for the blob the waiver names: what a clone shows about it, which refs reach it,
whether the branch's files are in this history byte for byte, which objects the deletion
removes, a rehearsal of the deletion and of the restore in a scratch clone, and the owner's
steps with the commands filled in. Three targets go with it:

| Target | What it does | Changes |
|---|---|---|
| `make waiver-cleanup-check` | recomputes the evidence from this clone, reruns the rehearsal, compares with the committed report; exits 2 if the clone lacks the branch | nothing |
| `make waiver-cleanup-observe` | the same, plus one `git ls-remote`; rewrites the report | the two report files |
| `make waiver-removal` | after the deletion only: refuses while any ref here or on the remote reaches the blob; then empties `HISTORY_WAIVERS`, updates this section and `docs/HANDOFF.md`, appends a decision entry with what it observed | tracked files in the work tree |

None of them deletes a branch, pushes, or changes a ref. `docs/patches/history-waiver-removal.patch`
is the same file edit as a patch; a test keeps it equal to what the script generates and
applicable to `HEAD`.

`docs/HISTORY-WAIVER-FOLLOWUP.md` (D138) is generated by `scripts/history_waiver_followup.py`
and takes three things that page says it does not establish. It judges the hand-merged
Makefile rule by rule. It records what GitHub's REST API says about forks, pull requests,
branch protection and its own comparison of `HEAD` with the branch. And it runs the whole
post-delete path against a scratch remote: `make waiver-removal` refusing before the deletion
and editing after it, then `make space-stats` and `make -k validate` on the tree that leaves.
That run is why the runbook has a sixth step: the decision entry the removal appends changes
the Space's statistics, so the two gates that hold the dated snapshots to the tree (D125) fail
until the snapshots are retaken on the pushed commit. The rehearsal holds that they are the
only gates that fail.

| Target | What it does | Changes |
|---|---|---|
| `make waiver-followup-check` | offline: the page is the rendering of its record, no recorded check failed, the rehearsal is of the removal edit as it stands and appended the entry number that is still the next free one in `docs/DECISIONS.md`; in a clone that holds the branch, each section names a commit in `HEAD`'s history and the clone's half of GitHub's comparison is recomputed and equal (D156); runs inside the test suite | nothing |
| `make waiver-followup-clone` | the Makefile judgement, from this clone | the two follow-up files |
| `make waiver-followup-github` | read-only requests to GitHub's REST API; `HEAD` must be pushed for the comparison | the two follow-up files |
| `make waiver-followup-rehearse` | the post-delete path in a temporary scratch remote and clone, `make -k validate` included | the two follow-up files |

The scratch remote is a local repository. GitHub's side of the deletion, and CI on the commit
that removes the waiver, are still unobserved until the owner does it.

## What is frozen

`docs/FROZEN.sha256` is in `sha256sum` format and lists both registrations, the rubric, every
drawn sample under `data/membership/`, the human labels under `data/labels/`, and the gold-set
judge output under `data/gold_judged/`. It was written from the files as they stood at the
commit that introduced it; the digests it gives for `docs/PREREG-V2.md` and the two V2
manifests are tested equal to the ones `docs/PREREG-V2.md.sha256` and `docs/PREREG-V2.md`
already publish.

`python3 scripts/check_frozen.py --write` adds lines for new frozen files and never replaces
one. Changing a frozen file therefore takes a hand edit to the manifest in the same diff, and
`AGENTS.md` rule 1 requires the `docs/DECISIONS.md` entry beside it. Labels are included on
purpose: a future labelling batch is a recorded event, as D085's was, and now also a
one-line manifest change that a reviewer sees.

The manifest proves the files have not changed *since it was written*. It says nothing about
edits before that; `git log -- <path>` is the record for those, and each such commit names
the `docs/DECISIONS.md` entry it was made under.

## CI

`.github/workflows/ci.yml`:

- Runs on pushes to `main`, `sprint/**`, `hillclimb/**`, `integration/**` and `release/**`,
  on every pull request, and by hand (`workflow_dispatch`). `docs/CI-COVERAGE.md` has the
  table of what runs when (`docs/DECISIONS.md` D110).
- `permissions: contents: read`, `persist-credentials: false`, no `pull_request_target`.
- Every action is pinned to a commit SHA with its version in a comment. A test fails on an
  unpinned `uses:`.
- Full history is fetched; the privacy gate runs with `--require-history` and the secret scan
  with `--history`, so both fail rather than pass vacuously if the clone is shallow. They are
  a job of their own (`history`), so a refusal there no longer skips the other gates. On a
  history refusal the scan prints which refs reach the blob and whether `HEAD` does.
- The freeze gate runs with `--base` against the pull request's base; against the default
  branch for a push or manual run on any other branch; against the previous head for a push
  to the default branch. `scripts/ci_freeze_base.py` resolves it and fails the run if a base
  the event names is not in the clone.
- `scripts/check_ci_workflow.py` runs as a step and in `make validate`: a trigger, a required
  step or one of the lines above cannot be removed without it failing.
- `make validate` runs through `scripts/validation_log.py`, so `validation-log/validate.log`
  carries the validation-log-v2 head/interpreter/command envelope and the wrapper exits with
  `make`'s own status (D236). It is uploaded as an artifact of its own, not folded into the
  `ci-provenance` reports whose committed observation shape predates it. After validation, the deterministic gate runs again with the slow
  generators and the DINOv2 re-extraction (D127), keeping what a refusal regenerated (D126), and
  `git diff --exit-code` requires the tree to be what was checked out.
- The provenance record and the validation log are uploaded as artifacts, on failure too.
- The Space job runs the release-hygiene gate over the built `space/dist/`.

## What these gates do not do

Published as limits.

- **The content-leak check needs `docs/private/` to exist.** CI does not have it and says so
  in its log. That check protects only on the owner's machine, before a commit or a publish.
  It matches whole lines; a paraphrase, a private sentence reflowed across lines, or a line
  under 40 characters passes.
  `docs/PRIVACY-COMPARE.md` is the protocol for the other machines: canary tokens that any
  clone can search for, and a receipt the owner's machine writes after a comparison that also
  reads word runs and history. It moves nothing private. No receipt is claimed here;
  `make check-privacy-compare` prints the state.
- **The secret scan is pattern-based.** A credential with no recognisable prefix, outside an
  assignment to a credential-named variable, passes. It is not a substitute for provider-side
  push protection or for rotating a key that was ever committed.
- **History checks cover reachable commits in this clone.** A leak on a branch that was
  deleted locally but still exists on a remote or a fork is not seen.
- **The deterministic gate claims Python 3.11.** D102 F4 records why other interpreters
  differ in the last digit. On another interpreter the gate prints that it checked nothing and
  exits 0 locally; CI passes `--require-claimed-python` and would fail instead.
- **Not regenerated:** anything that needs a judge deployment, the gated corpora, or the
  evaluation parquets -- the E2/E5 runs, gold-set judging, H2's responses, the samples drawn
  under `data/membership/` other than the two V2 manifests, `data/rung1_distillation.json`
  and the probe itself, `space/public/data/frames.json` and the atlas. Those are covered by
  the freeze manifest or the provenance digests, which detect a change but cannot say the
  committed bytes are right.
- **`paper/generated/provenance.tex`** stamps the content commit (D111), which moves with every commit that is not a stamp; that one line is
  excluded from the comparison and the rest of the file is not.
- **The release-hygiene gate does not build `hf/`.** It checks the tree if an exporter has
  already written it. Run `make hf-dataset hf-model release-hygiene` before an upload.
- **Nothing here publishes, and nothing verifies a publish.** `AGENTS.md` rule 5's last
  sentence -- verify the ignore rule survived the publish path -- is still a manual step
  against whatever was uploaded.
