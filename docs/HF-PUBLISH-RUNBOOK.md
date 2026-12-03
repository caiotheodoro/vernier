# Hugging Face publish: the operator's runbook

The procedure for uploading the committed publish plan to the Hub, and for undoing it
(`docs/DECISIONS.md` D196). It is written for the repository owner, who is the only person
who uploads. No agent, no CI job and no `make validate` step uploads, and none holds a Hub
credential.

This file carries no digest, revision or count. Those belong to one plan and are stale at the
next: `make hf-operator-sheet` prints this procedure for the committed plan, with the values
each step must show. `docs/HF-PUBLISH-PLAN.md` is the plan; `docs/HF-PLAN-CONTINUITY.md` is
how each plan differs from the one before it.

## What exists and what does not

- Three Hub repositories are targets: a dataset, a model and a Space. The plan says, per
  repository, which files an upload adds, updates and deletes.
- No upload has been made by this tooling. `docs/HF-PLAN-CONTINUITY.md` counts the committed
  plans that record one.
- The upload path and the rollback path have each run to the last step before a request, with
  a recording stand-in for the Hub's API, where no connection could be opened. Neither has run
  against the Hub. What the Hub does with a commit whose parent has moved, and with a commit
  that writes and deletes in one request, is the library's documented behaviour and is not
  observed here.

## The steps

Run them in this order, on a clean checkout of the commit to be published. The numbers are
the sheet's.

1. **Hold the bytes.** `make hf-ready`. Offline, no credential. It builds the Space, holds the
   build to the plan's hashes, writes the plan and every staged file to `hf/package/`,
   verifies that directory, and runs the upload path on it dry. The dry run counts the
   connections it attempted and fails if the count is not zero. If the plan no longer
   describes the checkout, this step fails and names the file: retake the plan (`make space`,
   `make hf-plan`, commit, `make hf-plan-continuity`) and start again.
2. **Keep what the Hub serves now.** `make hf-rollback-snapshot`. Network, anonymous,
   read-only. It fetches every file of each repository at the revision the plan observed into
   `.hub-rollback/` and keeps a file only when it is the one the plan's listing names, by git
   blob id or LFS SHA-256. It prints the SHA-256 of the snapshot's record: write it down
   somewhere that is not this checkout. Then `make hf-rollback-dry-run` prints the commits
   that would undo the upload and names each file whose restoration would put a retracted
   figure back.
3. **Preflight.** `make hf-operator-preflight`. Offline, writes nothing. It prints each link
   between the committed plan, the package and the snapshot, and ends `READY FOR THE OWNER`
   or `NOT READY`. Do not upload on `NOT READY`. Then read `make hf-operator-sheet`: it lists
   what the upload makes public, the places the upload can stop, and ends with a checklist
   whose every line quotes the text a command must have printed. Tick it as you go.
4. **Upload.** `HF_TOKEN=... make hf-publish-package`. This is the only step with a
   credential. It repeats step 1, observes the Hub again, and sends one commit per repository
   that has something to change, each naming the revision just observed as its parent. It
   sends nothing unless what it observes is what the plan observed: see "When the Hub moved
   after the plan was taken". Take the credential out of the environment afterwards.
5. **Record it.** Commit the rewritten `docs/HF-PUBLISH-PLAN.json` and
   `docs/HF-PUBLISH-PLAN.md`, then `make hf-plan-continuity` and `make availability`, and
   commit those.

## The digest chain

Each link is checked by a command, and step 3 runs the offline ones together.

| Link | Checked by |
|---|---|
| The plan's package digest is the digest of the staged files it lists | `make check-hf-publish`, step 3 |
| The plan's staged files are this checkout's (dataset and model exports, tracked Space files) | `make check-hf-publish`, step 3 |
| The built Space is, file for file, the plan's | `make check-space-build`, inside step 1 |
| `hf/package/` holds exactly the plan's bytes, and its `SHA256SUMS` hashes to the package digest | `make hf-package-verify`, step 3 |
| Every file the upload path would send has the size and SHA-256 the plan names | `make hf-publish-dry-run`, inside step 1 |
| The plan is the last one `docs/HF-PLAN-CONTINUITY.md` covers | `make check-hf-plan-continuity FRESH=1`, step 3 |
| `.hub-rollback/` holds the Hub's files at the revisions the plan observed | `make hf-rollback-verify`, step 3 |
| The Hub still serves those revisions, with the listings the plan recorded | not checked offline; step 4 compares them before its first request and stops when one differs |
| The commits step 4 sends are the ones the plan lists | step 4, before its first request; the dry run inside step 1 for the package |
| Wherever the upload stops, the undo is the accepted commits inverted, and a repeat after a partial upload is refused | `make hf-failure-rehearsal`, step 3 |

## What an upload makes visible

- The repositories are public. A commit is readable by anyone when the Hub accepts it. There
  is no draft and no review step on the Hub side.
- An upload adds a commit. It removes none. A file the upload replaces or deletes stays
  readable at the revision that held it, by that revision's address. The snapshot record
  under `docs/observations/hf-rollback/` holds one observation of this per repository: a
  revision that was no longer the head, listed and read anonymously.
- So the upload takes the retracted manipulation ECE (D097) off each head that serves it and
  does not take it off the Hub. Removing it from a repository's history is a different
  operation, which this tooling does not perform and this runbook does not recommend
  without a decision entry.
- The upload does not change who can read a repository or any of its settings. It writes and
  deletes files.

## When the Hub moved after the plan was taken

Step 4 observes the Hub and builds a plan from what it sees. It compares that plan with the
one in the package: each repository's head, each listing, the digest of the staged bytes, and
the commits. If any differs it prints the difference and `refusing to upload`, sends nothing,
and leaves the committed plan as it is. This is so that the commits sent are the ones the
sheet listed, on top of the Hub state the snapshot of step 2 holds. Without it a head that
had moved would be planned around, and commits nobody had read would be sent.

What to do: find out what moved the head. Then `make hf-plan`, commit the plan,
`make hf-plan-continuity`, commit, and start again from step 1. Step 2 will then refuse to
replace the snapshot, which is of the earlier revisions. If the earlier state is one you may
still want back, keep it and take the new snapshot elsewhere (below); if not, move it aside.

`make hf-publish`, the older command that stages from the checkout without a package, makes
the same comparison with the committed plan.

## When the upload fails part way

The commits are not one transaction. Each is sent only after every file of every commit has
been re-hashed against the plan, so a file that changed on disk stops the upload before the
first request. After that, a commit the Hub refuses stops the run and leaves the commits
before it published.

`make hf-failure-rehearsal` derives each place the upload of the committed plan can stop,
from the plan's listings alone: offline, with no credential, no package and no snapshot. For
each it prints which repositories are published, the commits that would undo exactly those,
and whether a repeat of step 4 would be let through. The sheet carries the same table.

After a stop, choose one:

- **Undo** (step 6), with the snapshot and the SHA-256 of step 2. It restores the
  repositories that were published and sends nothing to the others.
- **Go on.** A repeat of step 4 as it is will be refused, because the published repository's
  head is no longer the one the plan observed. `make hf-plan`, commit the plan,
  `make hf-plan-continuity`, commit, then the sheet again from step 1. Do not retake the
  snapshot into `.hub-rollback/`: it is the only local copy of what the Hub served before the
  first commit, and `make hf-rollback-snapshot` refuses to replace a snapshot of other
  revisions. Take the second one into another directory with
  `python3 scripts/hf_operator.py --snapshot`, and name that directory to the preflight with
  `--snapshot-dir`. An undo back to the state before the first commit still uses the first
  snapshot and its SHA-256.

## 6. Undoing an upload

    HF_TOKEN=... python3 scripts/hf_operator.py --rollback .hub-rollback --expect-record-sha256 <the SHA-256 written down in step 2>

- It needs the snapshot of step 2. After an upload the committed plan describes the new Hub
  state, so the record's SHA-256 is what ties the snapshot to the state before.
- It observes the Hub and, for each repository whose head differs from the snapshot, sends
  one commit that writes back what differs or is missing and deletes what the snapshot does
  not hold. Files the Hub manages are left alone. `--target` limits it to one repository.
- It is a further commit. What the upload published stays readable at the revision the
  upload created.
- It refuses to restore a file that carries the retracted manipulation ECE unless
  `--restore-retracted-figure` is given. Where the upload was wrong, the first choice is to
  fix forward: correct the tree, retake the plan, upload again.
- It has no entry in the Makefile, so that it cannot be reached by a typing error.
- Afterwards run `make hf-plan` and commit it.

## What this does not cover

- A person has not walked these steps with a credential.
- The rehearsal of the stops works from the plan's listings and a model of what a commit
  leaves. A test holds that model to a stand-in for the Hub that applies commits to bytes.
  The Hub itself has not been stopped part way.
- Between step 4's observation and its commits there is still a moment in which a head can
  move. There the refusal is the Hub's, by the parent each commit names, and is not observed.
- The commit message step 4 sends names the checkout's commit; where the plan was built from
  an earlier commit that stages the same bytes, the dry run's message names that one.
- The Space's runtime after an upload (whether the Hub rebuilds and serves it) is not
  checked by any command here; look at the page.
- The dataset viewer's answer for the `membership` config after an upload is read from the
  rebuilt plan and has not been observed to change.
- Deleting or making private a Hub repository, and rewriting its history, are outside this
  tooling.
