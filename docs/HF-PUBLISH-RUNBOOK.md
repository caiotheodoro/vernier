# Hugging Face publish: the operator's runbook

The procedure for uploading the committed publish plan to the Hub, and for undoing it
(`docs/DECISIONS.md` D195). It is written for the repository owner, who is the only person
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
   what the upload makes public.
4. **Upload.** `HF_TOKEN=... make hf-publish-package`. This is the only step with a
   credential. It repeats step 1, observes the Hub again, and sends one commit per repository
   that has something to change, each naming the revision just observed as its parent.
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
| The Hub still serves those revisions | not checked offline; the upload names each as a commit's parent |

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

## When the upload fails part way

The commits are not one transaction. Each is sent only after every file of every commit has
been re-hashed against the plan, so a file that changed on disk stops the upload before the
first request. After that, a commit the Hub refuses stops the run and leaves the commits
before it published. `make hf-plan` then observes the Hub and lists what is still to change;
either repeat step 4 from step 1, or undo (step 6).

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
- The Space's runtime after an upload (whether the Hub rebuilds and serves it) is not
  checked by any command here; look at the page.
- The dataset viewer's answer for the `membership` config after an upload is read from the
  rebuilt plan and has not been observed to change.
- Deleting or making private a Hub repository, and rewriting its history, are outside this
  tooling.
