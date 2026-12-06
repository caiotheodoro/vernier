# CI coverage: which pushes are validated, by what, and what was observed

`docs/PRIVACY-CI.md` describes the gates. This file is about whether they run: which refs
start the workflow, which checks only exist there, what a run compares a branch with, and what
GitHub was seen to do. `docs/DECISIONS.md` D110 is the entry. Counts are not quoted here; every
gate prints its own, and `docs/CI-RUNS.md` is generated.

## The gap this closes

`.github/workflows/ci.yml` ran on pushes to `main` and `sprint/**` and on pull requests. The
work of the hillclimb program lands on `hillclimb/**` branches that are pushed and integrated
without a pull request. For those branches:

| | before D110 | now |
|---|---|---|
| a push starts a run | no | yes: `hillclimb/**`, `integration/**`, `release/**`, beside `main` and `sprint/**` |
| a run can be started by hand on any other ref | no | yes: `workflow_dispatch` |
| history-wide privacy gate and secret scan (`--require-history`, `--history`) | not run: `make validate` runs the work-tree forms | run, in their own job |
| freeze gate with a base (`check_frozen.py --base`) | not run | run, against the default branch |
| slow deterministic generators on the claimed interpreter | not run unless someone ran them locally | run; since D127 with the DINOv2 re-extraction as a numeric check |
| the Space build and the hygiene gate over `space/dist/` | not run | run |

`docs/CI-RUNS.md` records that the integration branch this work was cut from had no run of the
workflow at the time it was observed.

The freeze gate had a second gap that did not depend on triggers. Its base was the pull
request's base, or the previous head of the pushed branch. The first push of a branch, a
forced push, a rerun and a manual run have no usable previous head, and those runs checked the
manifest only. A branch that edits a frozen file and rewrites its `docs/FROZEN.sha256` line in
the same push passes a manifest-only check. `tests/test_ci_coverage.py` builds that branch in a
scratch clone, shows the manifest check passing on it, and requires the resolved base to catch
both the file and the rewritten line.

## What runs when

| Event | Starts a run | Freeze-gate base (`scripts/ci_freeze_base.py`) |
|---|---|---|
| pull request, any base | yes | `origin/<base branch>`; a base that is not in the clone fails the run |
| push to `main` | yes | the previous head, if it is an ancestor of the new one |
| push to `main` with no such head (forced push) | yes | none: manifest check only, with a warning annotation on the run |
| push to `sprint/**`, `hillclimb/**`, `integration/**`, `release/**` | yes | `origin/main`: every commit the branch adds |
| push to any other branch | no | — |
| manual run (`workflow_dispatch`) on a branch other than `main` | yes | `origin/main` |
| manual run on `main` | yes | none: manifest check only, with a warning |

`check_frozen.py` diffs `base...HEAD`, so `origin/main` as base means "everything this branch
has that `main` does not", whatever the push that delivered it and whichever earlier run was
cancelled or never started. The default branch's name is read from the event, not typed.

A push run is no longer cancelled by the next push to the same branch. Under the previous-head
rule a cancelled run was a commit range that no run reported on. Only a pull request's
superseded run is cancelled now.

## Three jobs, none waiting on another

| Job | Runs | Needs installed |
|---|---|---|
| `history` | the privacy gate with `--require-history`, the secret scan with `--history` | nothing: standard library |
| `validate` | the freeze gate against the resolved base, the CI-coverage gate, `make validate` under the `validation-log-v2` envelope (the separate `validation-log` artifact, D236), the slow deterministic generators, the clean-tree check, the provenance record | the locked environment |
| `space` | `npm ci`, `npm run build`, the hygiene gate over `space/dist/`, and the built files against the hashes in `docs/HF-PUBLISH-PLAN.json` (D137); then the publish package rebuilt from the runner's checkout, verified, its upload path run dry, and its dataset loaded against `docs/HF-DATASET-LOAD.json` (D145) | node, and Python with `datasets` |

Until D110 the two history gates were the first steps of `validate`, and a refusal there
skipped every later step. The first run observed on GitHub did exactly that
(`docs/CI-RUNS.md`): the secret scan refused, and the freeze gate, `make validate` and the
deterministic gate never ran. The scan was right to refuse. It reads every ref in the clone,
the workflow's full-history checkout fetches every branch of the remote, and one of those
branches, `hillclimb/w1/vernier-artifact-release`, still carries the test-fixture key header
that D107 squashed out of the integrated branch. D107 said the scan would refuse in any clone
that had fetched that branch, until the branch is deleted; CI is such a clone.

Nothing was waived and the scan's scope was not narrowed to the commit under test. Two things
changed instead. The history gates are a job of their own, so a refusal there still makes the
run red and no longer hides what the other gates say about the commit. And on a history
refusal the scan now prints, per refused blob, which refs reach it and whether `HEAD` does;
the verdict is the same, and the log says whose history the blob is in.

The consequence is stated plainly: **while that branch exists on the remote, the `history` job
is red on every branch of this repository, `main` included once this workflow is there.**
Deleting the branch is the owner's act (D107 left it to the owner) and was not done here.

**After integration (D117).** The paragraphs above describe this lane's own branch. D109, a
separate lane merged into the same integrated branch, adds one waiver pinned to that exact
blob (`docs/PRIVACY-CI.md`). On a branch that carries both, the history scan prints the waiver
and passes while the branch still exists; `--no-waivers` gives the refusal described above.
The scan's rules and all-refs scope are as this lane left them. No run of the integrated
branch on GitHub had been observed when this was written.

## What the runs on GitHub found

`docs/CI-RUNS.md` has the runs. Two gates were red, neither on something this lane changed:

- `history`: the secret scan, for the reason above.
- `validate`: the slow deterministic gate. `data/h6_a8_predictions.json` regenerated on
  GitHub's runner did not have the committed bytes; the other ten generators reproduced there,
  and all eleven reproduce on the development machine. The cause and the size of the
  difference are not established. The generator, the committed file and the gate are
  unchanged. This gate runs only in the workflow, so before this branch family had runs
  nothing could have shown it.

The freeze gate, the CI-coverage gate and `make validate` passed on the runner in that run.

Since then the difference has been measured (D126: probabilities only, no class;
`docs/observations/dinov2-reextraction/`) and the two prediction files are regenerated from
committed features, with the backbone re-run as a separate numeric check (D127). On the
runner the committed features still gave confidences differing in the last digits, so those
two files are replayed numerically, classes exactly and confidences within 1e-9, and are no
longer compared by bytes (D129). The first green run's two reports are committed beside the
earlier evidence, and the re-extraction tolerances are set from them (D130). A push is
in a concurrency group of its own, so no pending run is displaced (D126).

## The integrated head's green run, and the red heads around it (D131)

`docs/CI-RUNS.md` now includes the third integrated branch: its head's run passed in all three
jobs, after three failed runs on earlier heads of the same branch. Three things follow from
that run and are kept in the tree, because a run's page is not a durable citation and its
artifacts expire.

| What | Where | What holds it |
|---|---|---|
| the run, its jobs and steps | `docs/CI-RUNS.{json,md}` | `check-ci-workflow`: the `.md` is the rendering of the `.json` |
| what the run uploaded: provenance, the fresh DINOv2 extraction, the offline replay | `docs/observations/ci-runs/<run id>/` | `check-ci-observations`: the run is in the record for the commit the reports name, and every artifact digest in the provenance record is that path's at that commit |
| the two tolerances of the re-extraction check | `FEATURE_ABS_TOL`, `PROBA_ABS_TOL` in `scripts/check_dinov2_reextraction.py` | `check-ci-observations`: each is five to ten times the largest difference any committed observation shows, by the one rule in `scripts/dinov2_observations.py` that `tests/test_dinov2_tolerances.py` also applies (D141; D131's gate alone asked for two to ten) |

`make check-ci-observations` is part of `make validate` and prints, per run, the runner's CPU
model and how many digests matched, and per tolerance the measurement and the ratio.

Since D141 a run's uploaded reports are committed once, under `docs/observations/ci-runs/<run id>/`
beside the run's provenance record; `docs/observations/dinov2-reextraction/` holds what did not
come out of a run's provenance artifact (the kept drift report, the freezing machine's own
re-extraction, the kernel experiment). The same gate refuses two files under
`docs/observations/` with the same bytes, and prints, per tolerance, which file holds the
largest measurement and by what factor the machines on file differ from each other.

Since D164 a run's reports that the rule refuses for one reason only, the spread between the
machines on file, may be committed under `docs/observations/ci-runs-held/<run id>/` until the
dated entry the rule asks for exists. The rule does not read that directory and did not
change. The gate holds a held run to the record and to its commit like any other, refuses it
if the tolerances leave their band with it counted or if the rule no longer refuses it, holds
`held.json` beside it to what `--write-held-record` computes, and ends with a `NOT CLOSED`
line. `make check-ci-observations-admit-held` applies the rule to everything committed and
fails for as long as a run is held. One run is held; `held.json` says which, why, and what the
rule says with it admitted.

Since D173 `docs/DINOV2-OWNER-DECISION.{json,md}` hold what the owner's entry can be chosen
from: the evidence, the direction of the spread, and D141's comparison beside each
alternative on record. `tests/test_dinov2_owner_decision.py` holds the two files to what
`scripts/dinov2_owner_decision.py` computes; it adds no check to the rule and removes none.

**Every other branch.** `make ci-runs-all CONTAINED_IN=<branch>` records, for the head of every
branch of the remote, its newest run, the steps a failed run failed at, and whether the head
is an ancestor of the named branch's head. The closing lines of `docs/CI-RUNS.md` count the
heads that are not green and are contained in the green head, and list by name those that are
not. This is the answer available for a merged worker branch, whose own run cannot be made
green without pushing to it or deleting it:

- it does **not** turn a red run green. The table's conclusion column is the run's, and the
  count of failures is unchanged;
- it does say that every commit of a contained branch is in the history of a commit the
  workflow passed. What passed is the containing head's tree, so a change a later commit
  reverted is not vouched for by it;
- a head that is not contained and has no passing run carries commits nothing here is known
  to have validated. D131 names the two there are and the earlier entries that account for
  them.

**Limits.** The ancestry answer is GitHub's comparison at the time of the observation, not a
property this repository's gates recheck. The tolerances rest on two runner CPU models; D131
says what happens when a third exceeds them. And as before, the record cannot contain the run
of the commit that commits it.

## Which commit the run record is about (D140)

The record is a file in the tree, and a file is carried through a merge unchanged. D134 said
the record had been retaken on the merged tree when it was still a worker branch's and held no
run of the integrated branch; D140 corrects that and retakes it. The gates above hold the
record's form and the reports beside it. They do not ask whether the record is about the tree
it sits in, and "taken at `HEAD`" cannot be asked: the commit that commits a record has a run
the record cannot contain.

What can be decided offline is whether an integration came after it. A record taken with
`CONTAINED_IN` names the branch head it was taken for. `scripts/ci_runs_status.py` reads that
head and the history between it and `HEAD`, and `make ci-runs-status` writes one of three
statements into `docs/HANDOFF.md`:

| Between the recorded head and `HEAD` | The statement | What to do |
|---|---|---|
| no merge commit | the record is of this line of history | nothing; later commits have runs it does not show |
| at least one merge commit | the record predates an integration | push, `make ci-runs-all`, `make ci-runs-status` |
| the recorded head is not an ancestor | the record is of another history | the same |

`make check-ci-runs-status` is part of `make validate` and fails when the handoff does not
carry the statement the history supports. A record behind an integration passes when the
handoff says it is behind: the first push of an integrated head cannot have its own run
recorded yet. `make ci-runs-all` takes `ALSO="branch ..."` for further branches to list run by
run. Every branch the committed record names is carried forward whether or not it is named, never
fewer runs per branch than the record had, and a run committed evidence is filed under — a run
held under `docs/observations/ci-runs-held/` among them — refuses the write rather than drop
(D229); `ALSO` adds a branch the record does not already name.

**Limits.** No gate reads a decision entry, so a false sentence in one is contradicted by the
handoff of the same commit and not refused. An integration without a merge commit is not seen.
Without git history, in a shallow clone, or without the recorded commit, nothing is compared
and the gate prints that. Under a `pull_request` event the status is computed for the pull
request's head, not for the merge commit GitHub checks out.

## Closing the record on a final head

The table above ends at "push, `make ci-runs-all`, `make ci-runs-status`". After that the
paper's build stamp names the commit before the record and has to be retaken alone (D111), the
retake has to name every branch whose runs committed reports are filed under (D153), and the
head's run has to have finished and passed first. Each of those has been missed once and found
by a verifier. `scripts/ci_record_close.py` is the list as one command, run by the integration
on its pushed final head and not on a worker branch:

| Command | Network | What it does |
|---|---|---|
| `make ci-record-close-plan` | no | prints where the record stands and what a close would observe and commit |
| `make ci-record-close` | read-only GETs | records the pushed head's green run and retakes the stamp, in two local commits; pushes nothing |
| `make check-ci-record-close` | no | fails unless this head is closed |

`make ci-record-close` refuses, with nothing written, when tracked files have uncommitted
changes; when GitHub's head of the branch is not this commit; when that commit has no run, a
run that has not finished (`WAIT=minutes` polls it), or a run that did not conclude `success`;
when the full observation, judged in memory, does not list that run with every job `success`;
and when the retake would no longer list a run that a directory under
`docs/observations/ci-runs/`, `docs/observations/ci-logs/` or `docs/observations/ci-runs-held/` is
filed under. It names the
branches the committed record names plus the current one and `ALSO`, with at least as many runs
per branch as the committed record had. After writing it runs `check-ci-workflow`'s rendering
check, `check-ci-observations` and `check-ci-runs-status` on the three files and restores them
if one fails. The stamp is written by `scripts/export_paper_tables.py`; if that changes any
file but the stamp, or more of the stamp than its revision line, the stamp is not committed. A
red run is still recorded with `make ci-runs-all`: the close is for a head that passed.

`make check-ci-record-close` holds five things offline. The record names a branch head. That
commit is in this history and no merge commit lies between it and `HEAD`. The record's run of
it concluded `success` in every job. The tree at `HEAD` differs from the tree at that commit
only in `docs/CI-RUNS.json`, `docs/CI-RUNS.md`, the generated status block of `docs/HANDOFF.md`
and the revision line of `paper/generated/provenance.tex`. The handoff block and the stamp are
the ones this `HEAD` needs. So the tree GitHub passed is this tree apart from the statement
that it passed. Unlike `check-ci-runs-status` it fails on a record that predates an integration
even when the handoff says so, which is why it is not in `make validate`: the first push of an
integrated head has no run yet and has to be able to pass.

**Limits.** The two commits the close makes have runs of their own, which no record can hold;
the check shows only that their trees are a passed tree plus the record. Whether GitHub still
has the run needs the network. The availability snapshot, the publish plan and the paper
candidate record are not retaken by the close; none hashes a file the close writes, and
`make validate` on the closed head is what would say otherwise. The close writes no decision
entry and edits no sentence of the handoff outside the generated block. `tests/test_ci_record_close.py`
runs it against a stand-in for GitHub. No close made by it is committed on the branch that
added it: the worker who wrote it reports one rehearsal against GitHub in a scratch clone of
the seventh integrated head, whose two commits were discarded, and that report is not
committed evidence. The first committed close is the integration's.

The integrated branch of the wave before is listed run by run only if it is named: the close
names the branches the committed record names, and that record may have been a worker
branch's. `make ci-record-close ALSO="<the previous integrated branch>"` adds it; without it
that branch's head still appears in the table of every remote head, with its run and
conclusion.

### A green head is not a green branch

An integrated branch is pushed several times before its head passes, and the runs before the
last are red. The record always listed them as rows; three places let a reader take the newest
row for the branch, and each now says otherwise in words made from the rows:

| Where | What it says | Made by |
|---|---|---|
| `docs/CI-RUNS.md`, above the branches | how many of all the runs listed did not conclude `success` | `scripts/observe_ci_runs.py`, `green_chain_lead` |
| `docs/CI-RUNS.md`, under each branch's table | which runs of that branch did not, on which commits, and that a green newest run is about one commit | `green_chain_lines` |
| `docs/HANDOFF.md`, the run record's status block | the same for the branch the record was taken for, beside the sentence that gives its newest run | `scripts/ci_runs_status.py`, `red_line` |
| `docs/archive/README.md`, under the table of waves | per wave, the observed red runs on its branch at other commits than the one reported on | `scripts/evidence_archive.py` |

Those are functions of a record that is retaken. `docs/CI-RED-HISTORY.{json,md}`
(`scripts/ci_red_history.py`) is what stays: a ledger of every red run a committed run record
listed or an observation of GitHub's whole listing read, and of each commit a decision entry says was made while a gate refused it, with the
entry's sentence quoted and, where it was rerun, what the gate printed at the commit and at
its fix.

| Command | Network | What it does |
|---|---|---|
| `make ci-red-history` | no | copies the record's red runs into the ledger and rewrites the page; adds only |
| `make check-ci-red-history` | no | the page is the ledger's rendering; nothing a committed version of the ledger held is gone or changed; each quoted disclosure is in its entry |
| `make check-ci-red-history STRICT=1` | no | as above, and fails when the record lists a red run the ledger lacks, or when the ledger cannot be said to reach the commit checked (below) |
| `make ci-red-history-observe` | yes, read-only | reads every run of the workflow GitHub lists and adds the finished ones that did not conclude `success` on a commit of this history, whichever branch they were pushed to; appends what it read; writes nothing when the listing was not read to its end |
| `make ci-red-history-plan` | no | prints the horizon, the tail and the next commands in order |
| `make ci-red-history-chronology BRANCH=<branch>` | no | prints the runs the ledger holds for the branch oldest first, each against the head before it, and whether any observation lists a green run of it; writes nothing |
| `make ci-red-history-reproduce COMMIT=<sha>` | no | reruns a listed commit's gate at the commit and at its fix in scratch worktrees and writes what it did |

The check is not a prerequisite of `validate`; `tests/test_ci_red_history.py` runs it in `make
test`. It is not strict there: most commits of a branch are made between observations, and a
strict check would refuse each of them. Lenient, it prints `NOT CURRENT` (the record lists a
red run the ledger lacks) or `NOT COMPLETE` (below) and passes.

#### What `STRICT=1` can know, and the order that follows (D198)

Until the twelfth wave `STRICT=1` compared the ledger with the committed run record and with
nothing else. The record is of an earlier head, bounded per branch, and names only the
integrated branches, so the check passed at a head whose own three red runs it had no way to
know of (the eleventh verifier's N4), and no red run of a worker branch was ever in the ledger.

No commit records its own run: a run exists only after the commit is pushed. So the check does
not claim the head; it says where the ledger's knowledge ends.

- The **horizon** is the newest observation (`make ci-red-history-observe`) taken at an
  ancestor of the commit checked. It covers every run GitHub listed then on that commit and its
  ancestors, on any branch.
- The **tail** is the commits after it. `STRICT=1` passes when each changes only the record of
  runs (the ledger and its page, `docs/CI-RUNS.{json,md}`, the handoff's status block, the
  stamp's revision line) and prints them as `UNOBSERVED TAIL`. The run of a pushed tail commit
  is in no committed file until the next observation, which lists it, green or red.
- A tail with other work, or a merge, fails, unless the run record **bridges** it: the record
  names a later head, lists that branch's runs back to a commit the observation covered, all
  finished, and nothing after that head is more than the record. The bridge is of one branch;
  a run of one of those commits on another branch waits for the next observation, and the
  check prints that.
- A run that was unfinished when the nearest observation was taken fails until it is observed
  finished.

The order, for a branch that will be closed:

| Step | Command | Why here |
|---|---|---|
| 1 | push; wait for the run | a run exists only after the push |
| 2 | if it is red: fix, then `make ci-red-history-observe`, `make ci-red-history` and `make check-ci-red-history STRICT=1`; commit the two files alone | the next pushed head carries every earlier red run; a ledger commit after a green head would change the tree GitHub passed |
| 3 | push; repeat from 1 until a head is green | |
| 4 | `make ci-record-close` | refuses when its retake lists a red run the head's ledger lacks (`ALLOW_LEDGER_BEHIND=1` goes on and says so) |
| 5 | `make check-ci-record-close`, `make check-ci-red-history STRICT=1` | both offline; the second names the commits it cannot speak for |

What it does not hold. An observation is a reading of what GitHub listed at one time: a run
GitHub no longer lists, a run created or rerun after the reading, a run of another workflow and
a run on a commit that was not in the history the observation was taken at are not in it. A
commit that was never a pushed head has no hosted run, and only commits an entry
names are listed; no commit between two pushed heads is tested. An entry is held to the
versions of the ledger reachable from the commit checked, so a history rewritten without them
is not noticed, and in a shallow clone nothing is compared and the check says so. Whether an
observation was really taken at the commit and time it names is not checkable offline; the
check holds only that it is no earlier than the runs it added and that it was not edited after
it was committed.

### The head the previous close left

The two commits a close makes are pushed, and GitHub runs the workflow on the second. The
record that made them cannot show that run, and until the ninth wave nothing did: the eighth
close recorded `4f5f0e9` and left `7a4da8d`, and the only statement of how the run of `7a4da8d`
ended was a verifier's report, written from an API read that is not in the tree. The next close
is the first that can record it. It now does so by derivation, or refuses:

| Command | Network | What it does |
|---|---|---|
| `make ci-record-previous-close` | no | prints which commit the close before left as the head and whether the committed record lists a run of it |
| `make ci-record-close` | read-only GETs | as above, and writes what its retake shows of that commit under `previous_close` |
| `make check-ci-record-close` | no | as above, and rederives `previous_close` and fails when it is absent or differs |

The commit is not named by anyone. From the record being replaced the close takes the head
that record names; from history, the single line of commits after it whose trees differ from
it only in the three record files and the stamp's revision line. The last of them is the head
that close left. The retake must list a run of that commit, in a branch's table or under a
remote head, and every listed run of it must have finished; otherwise nothing is written.
A run of it that failed does not stop the close: it is recorded, and printed. GitHub lists
runs by commit, so a branch pushed at that commit with no commit of its own has a run of it
too, and the account says which branch each run was for. `docs/CI-RUNS.md` renders the account
under "The head the previous close left" with two dates, the one the head was committed and
the one this record was observed, and says in words that it is written after the fact.
`--allow-unlisted-previous-close` (not wired to a Make variable; it is for a branch GitHub no
longer has) writes "Not listed" instead of refusing.

What this corrects and what it does not. The correction is late and says so: the run is
recorded by the close of the wave after, and no file is edited to make it look otherwise. The
handoff's status block of the earlier head is replaced, as every close replaces it; the earlier
record stays in history as it was committed. A record written before this existed has no
`previous_close`, so `make check-ci-record-close` now fails on the eighth close's record with
"it was not written by `make ci-record-close`". A tree that holds this code differs from that
record's head in more than the record, so the check fails on it for that reason as well.

A branch pushed at the head being closed, with no commit of its own, has a run of that commit
as well, and it may be the newest. The newest run of the commit must still have concluded
success, whichever branch it was for. The run the record cites, with its jobs, is the newest
one that was for the branch itself, and it must be green too. Before the ninth wave the close
looked the newest run up in the branch's table, where another branch's run never is, and
refused with "raise RUNS", which no value of `RUNS` could satisfy. The handoff's status block
names the newest run of the commit, so in that case it and the close's commit message name
different runs of the same commit; both are in the record.

### The integration report's status, a wave late

An integration report is written before its last run ends and is archived unedited
(`docs/archive/`, D151). What later settled a sentence of it is a settlement in the archive's
manifest, each one a command with two quotations. `scripts/settlement_plan.py`
(`make evidence-archive-settle WAVE=<n>`) takes them from `scripts/settlement_plans/wave-<n>.json`,
written when the reports are read: every pairing is held to the archive's own rules before any
is written, all are recorded or none, and one already recorded by hand is skipped. Each keeps
the commit and the time it was recorded at, which is how the index shows that a correction
came after the report and by how much. `scripts/settlement_plans/wave-8.json` pairs the eighth
integration report's sentences that its final head had no full `make validate` and no awaited
run with the run of `7a4da8d` and the eighth verifier's lines.

### A filtered listing that is behind (D178)

The runs of a branch are asked of GitHub with `?branch=` and the runs of a commit with
`?head_sha=`. The ninth integration's close refused while both answers left out a run that
the workflow's listing without a filter, and the run's own URL, showed as finished. The
observation now reads that unfiltered listing as well, newest first and a bounded number of
pages, and adds to each filtered answer the runs of that branch or commit it lacks, each read
again from its own URL. `docs/CI-RUNS.md` ends with what was read and which runs were added.

| | |
|---|---|
| a run only the unfiltered listing shows, green in every job | added; the close goes through without waiting for the filter |
| a run only the unfiltered listing shows, red, unfinished, or with a job that did not succeed | added; the close refuses or waits exactly as for any such run |
| a filtered listing that did not answer | not replaced: the runs were not read, and the close refuses |
| the unfiltered listing did not answer | recorded as not read; `make ci-runs-all` still writes the filtered answers, and the close refuses |
| a run added that its own URL did not confirm (other status, other commit or branch) | kept as the listing gave it, marked, and the close refuses |
| a run older than the filtered answer's window | not added |

Nothing is taken out of a filtered answer, and the gate (`make check-ci-record-close`) reads
the committed record as before, with the two refusals in the fourth and fifth rows added.
`tests/test_ci_indexing_lag.py` holds each row.

### The order, for the integration of the tenth wave

1. Merge. `make evidence-archive-close WAVE=9 REPORTS=<dir>` if the merged tree does not hold
   the ninth wave's reports; settle and commit `docs/archive/`, `make check-evidence-archive`.
   As before, this comes before the close.
2. Push the head and let its run finish. `make ci-record-previous-close` names `d649a6c`,
   the head the ninth close left.
3. `make ci-record-close WAIT=40`. The record already names `hillclimb/w9-integrated-vernier`,
   so the retake lists that branch and writes how the run of `d649a6c` ended under
   `previous_close`. If the filter is behind, the output says which run was read from its own
   URL. Two local commits.
4. `make check-ci-record-close`, then push. The run of what is pushed is the eleventh close's to record.

### The order, for the integration of the ninth wave

1. Merge. `make evidence-archive-close WAVE=8 REPORTS=<dir>` if the merged tree does not hold
   the eighth wave's reports; then `make evidence-archive-settle WAVE=8`, commit `docs/archive/`,
   `make check-evidence-archive`. This comes before the close: the archive is content, and a
   commit of it after the recorded head is what `make check-ci-record-close` refuses.
2. Push the head and let its run finish. `make ci-record-previous-close` names `7a4da8d`.
3. `make ci-record-close WAIT=40 ALSO=hillclimb/w8-integrated-vernier`. Two local commits.
4. `make check-ci-record-close`, then push. The run of what is pushed is the tenth close's to record.

## What keeps it that way

`scripts/check_ci_workflow.py` (`make check-ci-workflow`, part of `make validate`, and a step
of the workflow itself) parses the workflow and fails if:

- `push`, `pull_request` or `workflow_dispatch` is gone, `pull_request_target` or
  `workflow_run` appears, or a trigger is narrowed by `paths`, `paths-ignore`,
  `branches-ignore`, or a `branches`/`types` filter on pull requests;
- a branch listed in `MUST_RUN_ON_PUSH` no longer matches a push filter. The list names `main`,
  the sprint branch, each integration branch a CI lane was cut from and each such lane's own
  branch, the next integration branch, and one name in each of the two reserved families. A filter using syntax the gate does not
  implement (`!`, `?`, `+`, `[...]`) is refused, not assumed to match;
- a required command is missing from its job, runs before a gate it must follow, sits behind
  `if:`, or cannot fail the run (`continue-on-error`, `|| true`, `set +e`). Only the two
  provenance steps and the history secret scan may carry `if:`, and only `always()` or
  `!cancelled()`, which make a step run after a failure too and never less;
- a required job (`history`, `validate`, `space`) is gone or carries `if`, `needs` or
  `continue-on-error`;
- the token's permissions are anything other than `contents: read`, a checkout persists
  credentials, the checkout of `history` or `validate` is shallow, an action is not pinned to a commit SHA, a
  job has no timeout, or `cancel-in-progress` applies to pushes.

`tests/test_ci_coverage.py` applies each of those as a mutation to the committed workflow and
requires the finding. The older assertions in `tests/test_privacy_ci_gates.py` are unchanged
and still pass.

No required check was removed, waived or narrowed. One step was added (the gate above), and
the two history gates moved to their own job with the same commands. The freeze step still
calls `check_frozen.py --base`; what changed is how the base is chosen.

## What was observed on GitHub

`scripts/observe_ci_runs.py` (`make ci-runs`, network, read-only, not in `make validate`) asks
the GitHub API for the workflow's runs on named branches and writes `docs/CI-RUNS.json`;
`docs/CI-RUNS.md` is its rendering, checked offline by the gate above. That file is the
evidence, and it carries the run ids, the event, the commit, the conclusion of every step, and
the number of pull requests open for the head.

What it is evidence for: that a push to this lane's branch, with no pull request, started the
workflow on GitHub, and what each job and step of each such run concluded, the red ones
included. What it is not evidence for is below.

## Limits

- **A green `validate` job beside a red `history` job is a red run.** Splitting the jobs made
  the rest of the validation visible; it did not make the run pass, and nothing here treats
  it as passing.
- **The history gates' verdict depends on which branches the remote has when the run starts**,
  not only on the commit. The same commit can be red today and green after a branch is
  deleted. That was already true and is now written down.

- **The observation is of an earlier commit than the one that records it.** Committing
  `docs/CI-RUNS.json` makes a new commit with its own run. The record names the commits it saw.
- **A branch outside the listed families gets no push run.** `scratch/idea` is validated only
  by a pull request or a manual run. A test states this so that it is not read as covered.
- **Branch protection and required status checks are GitHub settings.** They are not in the
  repository and nothing here reads or changes them. A red run on an integration branch does
  not stop anyone merging it by hand.
- **The freeze base on `main` after a forced push is still nothing.** There is no earlier
  commit to compare with that the event vouches for. The run says so in a warning and checks
  the manifest.
- **The comparison is with `origin/main` as it is when the run starts.** A branch that
  legitimately adds a recorded change to a frozen file (a new label batch under a decision
  entry, as D085 was) is red against `main` until that change is on `main`. That is the same
  result a pull request into `main` already gave.
- **The gate reads the workflow; it does not execute it.** A step that runs the right command
  in the wrong directory, or an expression that evaluates differently on GitHub, passes the
  gate. The observed run is the check on that, for the commit observed.
- **The branch-filter matcher implements literals, `*` and `**`.** That is all the workflow
  uses. It was compared with GitHub's behaviour only through the runs in `docs/CI-RUNS.md`.
- **Fork pull requests** run with a read-only token and no secrets, as before. Nothing here
  was tested from a fork.
