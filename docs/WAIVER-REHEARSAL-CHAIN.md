# The waiver's records: what goes stale, in which order it is retaken, and how a run is resumed

`docs/DECISIONS.md` D168. Written by hand; it holds no measurement. The order below is the table `STEPS` in `scripts/waiver_rehearsal_chain.py`, and `tests/test_waiver_rehearsal_chain.py` holds that table to the Makefile and to the tracked files.

## Why this exists

An entry appended to `docs/DECISIONS.md` turns `make validate` red in four places that are retaken by four commands: the post-delete rehearsal names the entry number the removal would take (D156), the Space counts entries and tests (D102), the two dated snapshots hash the Space's statistics (D125), and the paper's stamp names a content commit (D111). A second rehearsal, of the runbook's command lines as printed, reads the first one's record and is read by it (`scripts/history_waiver_owner.py`, `retake_order`). D161 did not merge that second rehearsal because it had no record; the order in which the two can be given records at all is part of what was missing.

## Commands

```
make waiver-chain-status            # offline, writes nothing; exit 0 nothing stale, 1 something, 2 no order exists
make waiver-chain-run FLAGS="..."   # retake what is stale, in order; run it again to resume
make waiver-chain-narrow            # offline, minutes: a probe before the long rehearsal
```

`status` asks each record the question its own check asks and prints the reason beside it. A check that could not start because a module is missing from the interpreter is printed as "could not be asked", is not ordered for a retake, and makes the exit 2: the record may be current, and retaking it would not say. For the two rehearsals the reasons are the ones `scripts/history_waiver_owner.py order` prints; a test holds the two programs to the same order in every state of the two records.

## The order, and what makes it necessary

| Step | Command | Comes after | Needs |
|---|---|---|---|
| `space-stats` | `make space-stats` | | |
| `removal-patch` | `python3 scripts/history_waiver_cleanup.py patch --write` | | |
| `cleanup-evidence` | `make waiver-cleanup-observe` | | network, pushed commit |
| `followup-clone` | `make waiver-followup-clone` | | |
| `followup-github` | `make waiver-followup-github` | | network, pushed commit |
| `post-delete-rehearsal` | `make waiver-followup-rehearse` | `removal-patch` | `--slow`, clean work tree |
| `runbook-rehearsal` | `make waiver-runbook-rehearse` | every step above but `space-stats` | `--slow`, clean work tree |
| `owner-decision-dossier` | `make owner-decision-dossier` | `post-delete-rehearsal`, `runbook-rehearsal` | offline; retaken again if the snapshots move it |
| `hf-plan` | `make hf-plan` | `space-stats` | network, pushed commit, clean work tree, the Space built |
| `availability` | `make availability` | `space-stats`, `hf-plan` | network, pushed commit, clean work tree apart from the plan's two files |
| `hf-plan-continuity` | `make hf-plan-continuity` | `hf-plan` | clean work tree: it reads the plan from the commit that holds it (D190); offline |
| `paper-stamp` | `make paper-tables` | `availability`, `hf-plan-continuity` | clean work tree; committed alone, last |

- Both rehearsals carry the digest of the removal patch, so the patch is settled first.
- The runbook's step 1 is the preflight, and a GO needs the cleanup evidence, all three sections of the follow-up record and a post-delete rehearsal of this checkout. So the runbook rehearsal is the last of the waiver's own records.
- The post-delete rehearsal runs the test suite on the tree the removal leaves. There the waiver table is empty, and the suite asks of the runbook record only that it exists and holds no failed step. A runbook record that is merely stale therefore does not block it, and the post-delete rehearsal goes first whenever both are stale.
- The owner-decision dossier byte-hashes the rehearsal, cleanup, runbook and snapshot evidence. It therefore stands after the waiver's two rehearsals; if a later snapshot retake moves the bytes it read, the detector marks it stale again and the resumable run retakes the same generated artifact. `scripts/post_delete_cascade.py` is the smaller removal-time cascade: the actual `apply-removal` retakes this dossier after writing the post-delete observation, before validation is asked of the tree.
- The one state with no order: a stale post-delete record and no usable runbook record. `status` exits 2 and says to go back to a commit where the post-delete record was current, run the runbook rehearsal there, and bring the later commits on top. That is the order this branch itself was built in: the runbook rehearsal was run on the merge commit, before D168 was appended.
- The continuity record (`docs/HF-PLAN-CONTINUITY.{json,md}`, D190) names the commit that holds the plan it ends at, so it is retaken after that commit exists. It sits after `availability` so that it needs no push of its own, and before the stamp, which is committed last. Its staleness is asked by `make check-hf-plan-continuity FRESH=1`; without `FRESH=1` a record that ends at an earlier plan passes and says it is behind.
- The plan and the availability snapshot are taken on one pushed head and committed together (D125, D197). For these two steps the other's uncommitted files are not changes to the work tree, and `run --commit` holds the plan's commit until the availability snapshot is taken: a commit between them would make `HEAD` a commit no remote has, and the push that cures it is one more head whose hosted run is red.
- This table ends at the stamp. The rest of a close (the run record, the ledger of red runs, the absence record, `make ci-record-close`) and the place of these steps among them is `docs/CLOSE-CHAIN.md` (`make check-close-chain`, `make close-chain-status`).
- The snapshots and the stamp are asked of the tree as it stands. They are of this checkout until a step before them is committed, so `status` lists them under "then ask again" and `run` asks again after every step.

## Resuming

What is stale is recomputed from the checkout at every step, so there is no state to restore: after an interruption, a crash or a new session, the same command is run again, and a step whose record is already of this checkout is not run a second time. `run` stops, with exit 3 and the line that resumes it, when the next step

- is one of the two rehearsals and `--slow` was not given;
- reads the remote and `--network` was not given, or no remote-tracking ref of the clone holds `HEAD` (push first; `run` never pushes);
- reads `HEAD` as committed and the work tree has changes (commit them, or give `--commit`, which commits each step's declared files and nothing else).

Before it starts a rehearsal it runs four cheap gates of `make validate` that a merge or an entry leaves stale (`CHEAP_GATES`), and does not start while one fails. Before the post-delete rehearsal alone it also runs the narrow probe below, and does not start it while the probe fails. In both cases the post-delete rehearsal would report the same failure at its end.

The journal under `.tmp/waiver-rehearsal-chain/` is not committed and is not what resuming rests on. It answers the one question the checkout cannot: whether a step started earlier is still running. If its process is alive, `run` starts nothing and exits 4. The seventh wave's integration began by finding a rehearsal already running from an interrupted session; this is that check as a program. Each step's output is kept beside the journal.

## The narrow probe

`make waiver-chain-narrow` builds the scratch remote and clone the post-delete rehearsal builds, deletes the waived branch there, applies the removal, rebuilds the Space's statistics, commits, and runs the waiver's four test files and nothing else. It finds a waiver test that fails on the tree the removal leaves before the long rehearsal is spent finding it. It is not a rehearsal: it writes no record, and every other gate of `make validate` is outside it. The suite's output is kept under the ignored `.tmp/waiver-rehearsal-chain/`.

Its first run on this branch failed, on two tests the long rehearsal would have reported at its end: this script's own table test required the removal patch to be tracked on a tree where the removal has deleted it, and a test of `tests/test_history_waiver_owner.py` asked for the removal's edit of the scan on a tree where no edit is left to make. Both were corrected to hold on either tree, and the probe then passed. Neither run is a committed record; D168 says the same and no more.

## Limits

- `status` without `DEEP=1` asks of the cleanup evidence only that its page is the rendering and its commit is in `HEAD`'s history; the recomputation is `make waiver-cleanup-check`.
- `hf-plan` and `availability` are judged by the exit code of `make check-hf-publish` and `make check-release-metadata`, which also fail for reasons a retake does not cure. The reason printed is the gate's last line.
- "Pushed" is judged offline from the clone's remote-tracking refs: what the last fetch or push saw.
- The run of the commands is tested with a detector and a runner written for the test, on a scratch repository. Against the real records `run --commit` was executed once on this branch: it retook and committed the Space's statistics and stopped before the post-delete rehearsal, asking for `--slow`. Neither rehearsal, no network step and no snapshot was run through this script here; the integration's run is the first of those.
