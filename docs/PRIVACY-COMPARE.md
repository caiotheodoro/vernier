# The privacy comparison on machines that do not hold `docs/private/`

`AGENTS.md` rule 5: `docs/private/` never leaves the machine. `make privacy-gate` compares the
text of that directory with the public tree, and `docs/PRIVACY-CI.md` publishes the limit: the
comparison runs only where the directory exists. On CI, on a fresh clone and on every shared
machine the gate prints that it had nothing to compare. Each integration since has repeated
that sentence, and the sixth wave's independent verifier carried it as an open item.

This file is the protocol that closes what can be closed without moving the private text, and
says what stays open. `scripts/privacy_compare.py` implements it; `tests/test_privacy_compare.py`
breaks it one way at a time.

The branch claimed no decision number. The change adds a tool, a document and tests; it changes no
measurement, sample, label, prompt, statistic or stopping rule, and it does not edit
`scripts/privacy_gate.py` or the prerequisites of `make validate`. `docs/DECISIONS.md` was
untouched on the branch so that the entry could be numbered when it was integrated: it is D160.

Section 4 was added later, on `hillclimb/w9/vernier-privacy-receipt-attestation`, under the same
arrangement: `scripts/privacy_receipt.py`, `tests/test_privacy_receipt.py`, four make targets and
this text. It edits neither `scripts/privacy_compare.py` nor `scripts/privacy_gate.py`, so the
receipt's schema and the tools a receipt hashes are what they were, and it adds no prerequisite to
`make validate`. It claimed no decision number and left `docs/DECISIONS.md` untouched; the entry
is the integration's to number.

## State of this tree

No receipt is committed. `make check-privacy-compare` prints `UNATTESTED`: no comparison of
`docs/private/` with any commit of this history is recorded in the repository. The machine this
protocol was written on does not hold `docs/private/`, so no receipt could be taken there, and
none was simulated. The first receipt is the owner's step (below). A test fails if this
paragraph and the presence of `docs/PRIVACY-COMPARE.json` disagree.

An absence record is committed: `docs/PRIVACY-ABSENCE.json` (section 4). It is not a receipt.
It was written by `make privacy-record-absence` on a shared machine that does not hold
`docs/private/`, and it says so in its own fields: `private.present` and
`private.comparison_ran` are both `false`. What ran there, on the commit the record names, is
the privacy gate with history and the canary search, with nothing found; the counts are the
record's. `make check-privacy-receipt` prints `ABSENCE-RECORDED` and where the record stands
against the tree it is read in: of this tree, or behind it by so many commits, merges, public
paths and blobs (section 4, "Where a record stands"). The record is committed alone, on top of
the commit it names, and this paragraph names no commit, so that the commit carrying the record
changes nothing the record's search did not read. Every later commit that touches a public
path puts the record behind, and every merge does so by the merged side's whole history. It is
retaken by the same command at the close of an integration, after the last commit that is not
the close's and before the paper stamp, where `make check-privacy-receipt FRESH=1` fails until
it is. The stamp and the run record follow it, so a closed head is behind its record by those
files alone and is held to `make check-privacy-receipt CLOSE=1` (section 4, "The close order");
between closes the record is left as the dated statement it is. Retaken or
not, it is no receipt and satisfies `REQUIRE=1` in no state. A test fails if this paragraph and
the presence of the file disagree.

## What was ruled out

Sending anything derived from the private text to the other machine, digests included. A file
of unkeyed line digests lets anyone holding the public repository confirm a guessed sentence,
and publishes how many lines the notes have. A keyed digest needs the key on the comparing
machine, which is the same exposure. So nothing derived from private content travels. Two
things travel instead, and both are public by construction.

## 1. Canaries: a leak a clone can see without knowing what leaked

`make privacy-plant` (operator's machine) writes a random token into `docs/private/.vernier-canary`.
With `PER_FILE=1` it also appends one, in an HTML comment, to every `.md` and `.txt` file under
`docs/private/` that lacks one. A token is the fixed prefix `vernier-private-canary-` followed by
32 hexadecimal digits from the system's random source. It is not derived from the file it sits
in. The command refuses where `docs/private/` is absent or where the ignore rule does not hold,
and writes nothing in either case.

`make check-privacy-compare` (any clone) searches the bytes of every tracked file, every
release tree the privacy gate names, and every blob any ref reaches, for a string of that shape.
One match fails. The token is reported by a 12-hex digest and a location. The shape itself is the
detector, so the clone needs no list of tokens and no receipt. The same check runs in the test
suite and in the pre-commit hook.

What it catches: a private file, or the directory, copied into the tree, into `hf/`, into the
built Space or into a packed binary, on any machine, including one that never held the notes.
What it does not: a paragraph pasted without its file's canary line. That case is the
comparison's.

No file of this repository may contain a string of the canary's shape. This document writes
the shape in words for that reason, and the tests build their tokens at run time.

## 2. The receipt: the comparison's result, bound to a commit

`make privacy-attest` (operator's machine, on a clean checkout of the commit to be published):

1. Refuses if `docs/private/` is absent, if it holds no line the gate would treat as distinctive
   (the comparison would be vacuous), if a tracked file differs from `HEAD`, or if the clone is
   shallow.
2. Runs a self-test in a scratch repository: a synthetic private sentence is planted as a
   verbatim quote, as a quote committed and removed, as a sentence reflowed across two lines
   with its case and punctuation changed, and as a file copy carrying a canary. Each detector
   must find its own, the unplanted repository must be silent, and no finding may carry the
   sentence. `make privacy-compare-self-test` runs this alone on any clone.
3. Runs the whole privacy gate with history required.
4. Compares the private text with every public file two ways: the gate's whole-line rule, and
   runs of `SHINGLE_WORDS` consecutive words with line breaks, case and punctuation ignored.
   The second is new. It closes two of the limits `docs/PRIVACY-CI.md` lists for the line rule,
   the reflowed sentence and the part of a sentence quoted inside another.
5. Compares the same way against every blob any ref reaches. The gate's content check reads
   the work tree only, so a private sentence committed to a public file and removed in a later
   commit passes it while remaining published. This comparison refuses it.
6. Searches for canaries as in section 1.

If anything is found, it prints the public location and a digest for each finding, writes no
receipt, and exits non-zero. Otherwise it writes `docs/PRIVACY-COMPARE.json`. The operator
commits that file alone on top of the commit it names.

The receipt's schema is closed. Every key is named in `validate_schema`, and every value is a
boolean, a non-negative integer, `null`, a hexadecimal digest, a UTC second or the schema's own
name. There is no field in which a sentence, a file name under `docs/private/` or a count of
private files or lines can be written, and `check` refuses a receipt with a key or a value
outside the schema. It holds:

| field | what it is |
|---|---|
| `commit`, `tree` | the commit compared and its tree |
| `tools` | SHA-256 of the three scripts as committed at that commit |
| `parameters` | the line threshold and the word-run window used |
| `release_trees` | for each release tree the gate names, `null` if absent on the operator's machine, else a digest of its files |
| `private` | four booleans: the directory existed, it held distinctive lines, it held the directory canary, every `.md`/`.txt` in it held a canary |
| `compared` | public files read, blobs read over all refs, blobs reachable from the commit |
| `findings` | five counts, all zero in any receipt that exists |
| `self_test` | six booleans, all true in any receipt that exists |
| `commitments` | two HMAC-SHA-256 values under a key that stays in `docs/private/` |

`make check-privacy-compare` (any clone) then requires: the schema; the exact bytes `attest`
writes; a commit this clone holds and that is an ancestor of `HEAD`; the tree of that commit;
the three scripts at that commit hashing to what the receipt says; the gate's line threshold and
a word-run window between `SHINGLE_WORDS` and `SHINGLE_WORDS_MAX`; zero findings; every
self-test true; and a count of blobs reachable from the commit equal to this clone's. Any
failure is a refusal, with or without `REQUIRE=1`.

It prints one of three states:

| state | meaning | exit |
|---|---|---|
| `UNATTESTED` | no receipt in the tree | 0; 1 with `REQUIRE=1` |
| `STALE` | a valid receipt, and public paths have changed since its commit, or a release tree present here differs from the one it hashed, or (operator's machine) the private notes changed; the paths are listed | 0; 1 with `REQUIRE=1` |
| `CURRENT` | a valid receipt, and nothing but the receipt itself differs from its commit | 0 |

`STALE` is the ordinary state between receipts, as it is for the other dated snapshots. It is
not a failure of `make validate`, because no machine but the owner's can cure it and a gate
that only one machine can turn green would be red everywhere else. `REQUIRE=1` is for the
moment before a publish (`hf/` upload, Space deploy, paper deposit), on the tree that will be
published.

## 3. A download of what was published

`make privacy-scan-tree DIR=<path>` reads a directory that need not be a git checkout: a
download of the Hub dataset, the built Space, an unpacked paper deposit. It searches the bytes
of every file for a canary, on any machine. On the machine that holds `docs/private/` it also
compares every UTF-8 file with the private text by whole lines and word runs, as `attest` does
for the tree. It writes nothing, skips `.git` and `node_modules`, does not unpack archives, and
refuses a directory with no file in it rather than report an empty scan as clean. A finding is
a location and a digest. It produces no receipt: what was scanned is a directory on one
machine, and nothing binds it to what a host serves.

## 4. Before the first receipt: the absence record, and importing a receipt

Until the owner takes a receipt, every machine that runs the gate reports the same gap in a
sentence of its own. Two things were missing: a fixed form for that sentence, which cannot be
read as a comparison, and a checked way for a receipt taken on the owner's machine to enter a
tree that has moved on. `scripts/privacy_receipt.py` adds both. It reads no file under
`docs/private/`.

### The absence record

`make privacy-record-absence` (a machine without `docs/private/`, on a clean full clone):

1. Refuses if anything sits at `docs/private`: a directory, an empty directory, a file or a
   dangling symlink. A machine that can run the comparison may not record that it could not.
   It also refuses a shallow clone, a tracked file that differs from `HEAD`, and a `HEAD` at
   which one of the four scripts is not committed.
2. Runs the privacy gate with history required and the canary search of section 1 over the
   tree, the release trees and every reachable blob.
3. Runs the controls below.

If the gate or the search found anything, or a control did not hold, it prints the findings and
writes nothing. Otherwise it writes `docs/PRIVACY-ABSENCE.json`. It is not a receipt.

| field | what it is |
|---|---|
| `commit`, `tree` | the commit the search ran on and its tree |
| `tools` | SHA-256 of the receipt's three scripts and of `scripts/privacy_receipt.py` at that commit |
| `private` | `present` and `comparison_ran`, both the constant `false` |
| `receipt_in_tree` | whether a receipt file was in the tree at the time |
| `searched` | public files and blobs the canary search read; blobs reachable from the commit |
| `findings` | two counts, the gate's and the canary search's, both zero in any record that exists |
| `controls` | one boolean per control, all true in any record that exists |
| `schema` | `vernier.privacy-absence/2`. A record of schema `/1` carries the first twelve controls and none on a merged history. It is still read as the dated statement it is, a note names its schema, and it never passes `FRESH=1`; it is retaken, never converted |

The schema is closed in the way the receipt's is. It has no `compared`, `parameters`,
`self_test` or `commitments` block and no count of line or word-run findings, so there is no key
under which the result of a content comparison could be written. `check-privacy-receipt` refuses
a record with `comparison_ran` or `present` true, with a key or a value outside the schema, not
in the bytes the command writes, for a commit that is not an ancestor of `HEAD`, or whose tool
digests, tree or blob count are not this clone's. The receipt's own validator refuses the record
as a receipt, and `make check-privacy-compare` does not read it: with a record and no receipt
that command still prints `UNATTESTED`.

`make check-privacy-receipt` (any clone, writes nothing) runs `check-privacy-compare` and then
holds the record. It prints one of four states:

| state | meaning | exit |
|---|---|---|
| `UNATTESTED` | no receipt and no record placed in this history | 0; 1 with `REQUIRE=1` |
| `ABSENCE-RECORDED` | no receipt; a valid record says the comparison did not run on the machine that searched the named commit, and how many public paths changed since | 0; 1 with `REQUIRE=1` |
| `STALE`, `CURRENT` | a receipt is in the tree and governs, as in section 2; a record beside it is reported as superseded when the receipt's commit includes the record's, and otherwise as of a commit the receipt does not cover | as in section 2 |

`ABSENCE-RECORDED` is `UNATTESTED` with a date and a commit. It is weaker than a receipt in
every respect and stronger than nothing in one: the sentence "nothing to compare" becomes a
file a test can hold to the history, instead of prose each integration retypes. No keyed
commitment covers it, since a machine without `docs/private/` holds no key. Anyone who can push
can type one, and what they would be typing is an admission.

In a shallow clone the record's form is checked and it is not placed in history; the state
stays `UNATTESTED` and a note says so. On the machine that holds `docs/private/`, a record in
the tree is reported as another machine's statement.

### Where a record stands: of this tree, or behind it

A record is of one commit, and it is read in trees that have moved on, across merges. The
command used to say only how many paths had changed since. It now computes the record's position against the work tree it is read in (`absence_position`), from
git alone:

| field | what it counts |
|---|---|
| `paths_changed` | tracked public paths that differ from the record's commit, uncommitted edits included |
| `untracked_public_files` | files in the work tree that git neither tracks nor ignores |
| `commits_since`, `merges_since` | commits reachable from `HEAD` and not from the record's commit, and the merges among them |
| `blobs_since` | blobs reachable from `HEAD` and not from the record's commit. A merge brings in every blob of the merged side, including those of paths the merged tree no longer has, so this can be above nought where `paths_changed` is nought |
| `tools_changed` | which of the four hashed scripts differ here from the record's digests: the record's gate, search and controls were then another version's |
| `carried_alone_on_its_commit` | whether the commit that carries the record's bytes changes that file only and has the record's commit as its one parent; a note says so when it does not |

The two record files are left out of every count. The record is **of this tree** when the
first two counts and `blobs_since` are nought, and **behind** otherwise. Neither is a new
state: both print `ABSENCE-RECORDED`, both exit 0, and both fail `REQUIRE=1`. "Of this tree"
dates the record and nothing else. The word `CURRENT` is kept for a receipt.

`make check-privacy-receipt FRESH=1` (`--require-absence-of-tree`) is for the close of an
integration on a machine without `docs/private/`. With no receipt in the tree it fails when
there is no valid record placed in this history (a shallow clone included), when the record is
of schema `/1`, or when the record is behind, and it names the counts. Where a receipt in the tree is `CURRENT` the receipt governs and
nothing is asked of the record; a `STALE` receipt excuses nothing, and neither requirement passes on a machine that holds
`docs/private` without a `CURRENT` receipt ("What the twelfth head's rule still let through"). It is not part of `make validate`, and cannot be: the commit
after the record's own puts the record behind, so the requirement holds at one point of a
close, on the commit that carries the record and before the paper stamp. A closed head is held
to `CLOSE=1` instead (next subsection). What this run of the command searched is this tree and this history; what the record's
machine searched stopped at the record's commit.

### The close order: where the record goes, and what a closed head is held to

The tenth verifier's finding N1: at the tenth integrated head `make check-privacy-receipt
FRESH=1` failed, the handoff's "retakes the record last, or leaves it and says it is behind"
was said only in the integration's report, and the order of the record among the commits of a
close had no rule. This subsection is that rule. It moves no evidence about the private text.
No content comparison has run on any machine, and nothing here simulates one.

**Why no order satisfies `FRESH=1` at a final head.** Three records each name a commit:

- the absence record names the commit its search ran on, and is committed alone on top of it;
- the paper's build stamp (`paper/generated/provenance.tex`, D111) names the newest commit
  that changed anything but the stamp, so the commit that carries the record makes the stamp
  stale, and the commit that retakes the stamp changes a public path the record never read;
- the run record (`docs/CI-RUNS.json`, `docs/CI-RUNS.md`, and the generated status block of
  `docs/HANDOFF.md`) is written by `make ci-record-close` after the pushed head's run has
  ended, and is followed by the stamp again.

A record retaken after the stamp makes the stamp stale; a stamp retaken after the record puts
the record behind. `make check-ci-record-close` refuses any path but the run record, the
handoff's block and the stamp's revision line after the head GitHub passed, so a record
retaken after the close fails that gate too. `FRESH=1` can therefore hold at exactly one
point: on the commit that carries the record, before the stamp. The tenth integration ran it
after, and it could not have passed there in any order.

**The order.** At the close of an integration, on a machine without `docs/private/`:

1. Everything that is not the close's: the merges, the decision entries, the rehearsals and
   the two dated snapshots (`make waiver-chain-run`, every step but the stamp), each committed.
2. `make privacy-record-absence` on that clean head; commit `docs/PRIVACY-ABSENCE.json` alone.
   `make check-privacy-receipt FRESH=1` passes here, and only here.
3. `make paper-tables`; commit the stamp alone. Push.
4. When the run of that head has ended green: `make ci-record-close` (the run record and the
   handoff's block in one commit, the stamp in another).
5. `make check-ci-record-close` and `make check-privacy-receipt CLOSE=1`. Push.

Any commit between steps 2 and 5 that is not one of these sends the order back to step 2.
Step 1 includes the ledger of red runs (`make ci-runs-all`, then the strict ledger tail
`make ci-red-history-observe`, `make ci-red-history` and `make check-ci-red-history STRICT=1`,
after the run of every pushed head has finished): its files are not among those a close writes,
so it cannot be retaken after step 2 (D197). `docs/CLOSE-CHAIN.md` is steps 1 to 5 as one table
with every phase of step 1 in order, and `make check-close-chain` walks it.
`make privacy-close-plan` (offline, writes nothing, searches nothing) says where the record
stands and which step is next.

**The standing of a record.** `absence_standing` puts a valid record in one of three places,
from git alone. Each prints `ABSENCE-RECORDED`; none is a receipt's word.

| standing | when | `FRESH=1` | `CLOSE=1` |
|---|---|---|---|
| `of-this-tree` | as above: no public path differs, no untracked public file, no blob entered since | passes | passes if the record is committed alone on its commit |
| `close-residue` | the record is behind, and only by what a close writes (below) | fails, and says the difference is close residue only | passes if this run's gate and search find nothing |
| `behind` | anything else | fails | fails, with each reason |

A record is behind by **close residue** only when all of these hold:

1. The first commit after the record's commit is the one that carries the record: one parent,
   the record's commit, and no other file.
2. No commit after it is a merge. A merge brings in a history the record's search never read,
   whatever its tree shows, so one whose sides each change only a residue file is refused too.
3. Every commit after it changes only `docs/CI-RUNS.json`, `docs/CI-RUNS.md`,
   `docs/HANDOFF.md` and `paper/generated/provenance.tex`; the handoff only inside its
   generated status block; the stamp only in its revision line. These are the files and the
   two patterns `make check-ci-record-close` allows, and a test holds the two lists equal. The
   rule is asked of each commit, not of the two end trees: a file added by one commit and
   removed by the next shows in no tree and its blob is in the history all the same.
4. No tracked file differs from `HEAD` and no untracked public file is in the work tree.
5. The record's schema is this script's and the four hashed scripts are the record's.
6. Each commit after the record's own is a step a close makes. The four paths are regular
   files before and after (no link, submodule entry, mode change, addition or deletion) and
   UTF-8 text; `docs/CI-RUNS.json` is one JSON object; the handoff holds exactly one status
   block and the stamp exactly one revision line, before and after; the revision line is a
   commit id and names the newest commit under it that changed any path but the stamp; no
   commit is empty; none changes the stamp together with the run record.

Rule 6 was added after the rule was attacked (`docs/PRIVACY-CLOSE-ATTACKS.md`, below). Rules
1 to 5 compare what is left of a file once the status block or the revision line is taken
out, and the two patterns are taken out wherever they match: a second block, a second
revision line, or any text typed where the commit id goes was free text that a close could
carry. `make check-ci-record-close` is unchanged and its two patterns are still the ones
this rule uses; rule 6 is asked in addition, by this script alone.

**What `CLOSE=1` does about the residue.** The record's machine did not read the residue's
blobs, and the rule does not pretend it did. `make check-privacy-receipt CLOSE=1`
(`--require-absence-of-close`) runs, on the tree it is read in, what `record-absence` ran: the
privacy gate with history required and the canary search over the tree, the release trees and
every reachable blob. With residue only, a clean gate and a clean search it exits 0 and says
that the residue was searched by this run. It refuses a record that is behind by more, one not
committed alone, one of schema `/1`, a shallow clone, and `--no-history`. It also refuses a
clone that holds a replace ref, a grafts file or an index entry marked assume-unchanged or
skip-worktree (local state that shows git a history or a work tree other than the committed
one), and it searches every reachable commit's message, author and committer fields and every
annotated tag's text for a canary, which a search of blobs does not read. Where a receipt in
the tree is `CURRENT` the receipt governs and nothing is asked; a `STALE` one is held to the
same residue rule, or the record is asked ("What the twelfth head's rule still let through"). `FRESH=1` is not relaxed: it still fails on
residue. Neither is in `make validate`; a worker branch meets neither.

**The tenth integrated head under this rule.** It does not meet it, and a test holds that
result to the history: between the record's commit and the head lie commits that retake the
waiver follow-up's rehearsal record, the publish plan and the availability record (the test
names the files), which no close writes. The record was taken before step 1 was finished. The same test shows that the
head's last commits, after the last of those, are residue commit by commit: with the record
taken at step 2 that head would have met `CLOSE=1`.

**Close controls.** `make privacy-receipt-controls` also builds one scratch clone that never
has a `docs/private/`, takes a record, commits it alone, and adds a stamp, a run record with
the handoff's block, and a stamp. `record-absence` runs these and writes nothing when one
fails. They are not written into the record: its `controls` block and its schema stay `/2`,
because a new key in a dated record changes rule 19 of the registered-boundary gate and the
fuzz reports that pin that gate's digest, which a worker lane does not rerun.

| control | what must happen |
|---|---|
| `close_record_of_tree_accepted` | the record committed alone is of this tree and passes `CLOSE=1` |
| `close_residue_accepted_where_required` | after the stamp, the run record and the stamp, the standing is `close-residue` over the four files and `CLOSE=1` passes, saying no comparison ran |
| `close_residue_refused_by_fresh` | the same head fails `FRESH=1` with one finding that names close residue |
| `close_residue_never_current` | the same head fails `REQUIRE=1` |
| `close_handoff_prose_outside_block_refused` | a commit that changes the handoff outside its status block is refused |
| `close_stamp_beyond_revision_line_refused` | a commit that changes a second line of the stamp is refused |
| `close_non_residue_path_refused` | a commit that adds any other public file is refused |
| `close_path_added_and_removed_refused` | a file one commit adds and the next removes is in no changed path and is refused |
| `close_merge_after_record_refused` | a merge whose sides each change only a residue file is refused |
| `close_uncommitted_residue_edit_refused` | an uncommitted edit to the rendered run record is refused |
| `close_untracked_file_refused` | an untracked public file is refused |
| `close_record_not_carried_alone_refused` | the record committed together with the stamp is refused |
| `close_canary_in_residue_refused` | a canary-shaped token in the rendered run record is found by this run's search, and `CLOSE=1` fails |
| `close_residue_not_regular_file_refused` | a commit that makes the rendered run record a link is refused |
| `close_residue_binary_refused` | a commit that writes bytes that are not UTF-8 text into the rendered run record is refused |
| `close_run_record_not_json_refused` | a commit that writes a sentence where the run record's JSON object was is refused |
| `close_second_status_block_refused` | a second status block, which the pattern removes with the first, is refused |
| `close_second_revision_line_refused` | a second revision line, which the pattern removes with the first, is refused |
| `close_stamp_not_content_commit_refused` | a stamp whose revision line is typed text, and one that names the record's commit, are each refused |
| `close_stamp_with_run_record_refused` | one commit that changes the run record and the stamp is refused |
| `close_empty_commit_refused` | a commit that changes no path is refused |
| `close_hidden_index_flag_refused` | an edit that `git status` does not show, under an assume-unchanged entry, is refused |
| `close_replace_ref_refused` | a merge shown as a one-parent commit by a replace ref passes the history rule and is refused for the replace ref |
| `close_canary_in_commit_message_refused` | a canary-shaped token in a commit message, which no blob holds, is found and `CLOSE=1` fails |

A test takes out one check at a time (the status-block pattern, the revision-line pattern, the
list of residue paths, the parents of a commit, the canary search, the untracked-file list, and
each function of rule 6, the clone's local state and the commit-text search) and requires the
controls about it to report `FAILED`.

#### The rule under attack

`make privacy-close-attacks` (`scripts/privacy_close_attacks.py`) starts from one closed scratch
head and adds, one at a time, a commit, a retake or a piece of local git state that no close
makes: against the residue rule, as retakes of a dated snapshot or of the record after the
record was taken, and against the stamp. It asks `CLOSE=1` under the rule as the eleventh
integration left it (that commit's script, read out of git and run as it was) and under this
tree's, and writes `docs/PRIVACY-CLOSE-ATTACKS.json` and `docs/PRIVACY-CLOSE-ATTACKS.md`: which
attacks passed then, which pass now, which function refuses each, and whether the stamp names
the content commit at each attacked head. It also walks the order above and choice B step by
step. The counts are in that report and are not typed here. `make
check-privacy-close-attacks` and `tests/test_privacy_close_attacks.py` regenerate it and
compare; the test also takes each guard out and requires an attack that names it to pass again.

Every scratch repository holds public sentences only. No `docs/private/` exists in any of
them, none is simulated, and a canary-shaped token is a fresh random string, as in the
controls. The report is evidence about the rule. It is none about the private text.

The attacks that still pass are declared in the script and listed in the report as limits:
a canary encoded before it is written, a sentence written by hand inside the status block or
typed as a value in the run record (the block and the rendering are `make
check-ci-record-close`'s to hold, and nothing compares the run record with what GitHub
served), a file this clone alone ignores, any number of well-formed close commits, and the
record retaken after the close (choice B below: `CLOSE=1` passes and the stamp is stale).

#### What the twelfth head's rule still let through

The thirteenth wave attacked the rule again, as the twelfth integrated head left it (that
commit's script, run as it was; the report's column "rule at the twelfth head"). Four
families passed it. The counts are the report's and are not typed here.

- **A canary where no blob is.** The search read blobs, and the messages and identities of
  the commits under `HEAD`. A canary-shaped token in the name of a branch or a tag, in the
  name of a file, in another header of a commit object, in a tagger field, or in the message
  of a commit that only another ref reaches passed. `scan_commit_text` now reads every commit
  and tag object any ref reaches, as git stores it; `scan_names` reads every ref's name and
  every tree object's entry names. `make privacy-record-absence` runs both and takes no
  record over such a history.
- **Git's environment.** `GIT_GRAFT_FILE` names a grafts file outside `.git`, and
  `GIT_REPLACE_REF_BASE` a namespace of replace refs other than the one the rule read; either
  showed a merge as a commit with one parent. `close_environment_reasons` refuses a run under
  any variable of `CLOSE_GIT_ENVIRONMENT`, `GIT_INDEX_FILE` apart when it names the clone's own
  index (a hook's).
- **A machine that holds `docs/private`.** `CLOSE=1` and `FRESH=1` passed on such a machine
  with a note. Both now refuse there unless a receipt is `CURRENT`: the comparison can run on
  that machine, so a head read there does not rest on another machine's statement that it could
  not. The directory is looked for in this work tree and in every other work tree of the
  repository (`git worktree list`), and `make privacy-record-absence` refuses in a linked work
  tree of a checkout that holds it. This closes the point the twelfth verifier left open
  (N6). A second clone on the same disk is not seen and is a declared limit.
- **A receipt in the tree.** Any receipt, however far behind, made `CLOSE=1` and `FRESH=1` ask
  nothing: a `STALE` receipt followed by a public document and a merge passed both. A receipt
  now governs only while it is `CURRENT`. Under `CLOSE=1` a `STALE` one passes when it is
  behind by close residue only (`receipt_residue`: the same six rules, with the receipt as
  the file committed alone), with this run's gate and search; otherwise the absence record
  is asked as if no receipt were there, and its commit must include the receipt's. Under
  `FRESH=1` a `STALE` receipt excuses nothing. What this was before: both requirements exited
  0 with the note "a receipt is in the tree and governs".

Nothing in these four moves evidence about the private text. The scratch `docs/private/` of
the third family is an empty directory, and the scratch receipt of the fourth was taken over
one file of synthetic words drawn at run time.

#### The owner's decision

The rule above is the default this tree now runs. It was chosen because it changes no other
gate: `make check-ci-record-close`, `make check-paper-stamp` and `FRESH=1` are what they were.
It is the owner's to keep or replace, and claims no decision number; the entry is the
integration's to number. The alternatives, and what each costs:

| | choice | what changes | what it costs |
|---|---|---|---|
| A | **Residue rule (implemented).** The record is taken at step 2; a closed head is held to `CLOSE=1` | a new requirement; nothing existing is relaxed | the record's date stops one step short of the head, and the residue is covered by the check's own search, which is run by whoever runs the check and is written nowhere |
| B | **Record last.** The record is retaken after the close and is of the final tree | the stamp's content commit must skip the record's file (D111), and `check-ci-record-close` must allow it after the passed head | two gates relaxed for a file that proves nothing about the private text; the record's carrier has a run no record shows |
| C | **Leave it behind and say so.** No requirement at a closed head | a sentence in the tree, generated or typed | the tenth head's state: a requirement that is named and fails, with the reason in a report |
| D | **Take the first receipt.** `make privacy-attest` on the owner's machine, imported at the close | the receipt governs while it is `CURRENT`, and then `FRESH=1` and `CLOSE=1` ask nothing; at a closed head it is `STALE` and `CLOSE=1` holds it to the residue rule | the owner's time; it is the only choice that compares anything |

**What the attacks add to the choice** (`docs/PRIVACY-CLOSE-ATTACKS.md`, "The order, step by
step" and the three attack tables). They move no evidence about the private text and decide
nothing; they say what each choice now rests on:

- A, as first written, let through every attack the report marks `passed` under the base
  rule. With rule 6, the clone checks and the commit-text search, what a closed head can
  carry past `CLOSE=1` is the report's list of limits, among them text inside a
  well-formed run record or status block. Keeping A is keeping those limits.
- The step table shows, in one scratch history, that no head of the order or of choice B has
  both `FRESH=1` passing and the stamp naming the content commit, and that `CLOSE=1` passes at
  every step of both. B's last state under `CLOSE=1` is therefore the same standing as A's
  (`close-residue`, after one more stamp); what B adds is a record dated one commit later and
  a carrier commit that `make check-ci-record-close` refuses unless that gate is relaxed.
- C needs none of this and holds nothing.
- D was untouched by the first report, which had no row with a receipt. The second has
  ("A receipt in the tree (choice D)", "Choice D, step by step" and "The four choices at
  their last head"), in scratch repositories with synthetic private words:
  - D has the same order problem as A. The receipt is `CURRENT` on the commit that carries
    it and nowhere after: the stamp puts it `STALE`, so `REQUIRE=1` fails at every closed head
    of D, as `FRESH=1` does at every closed head of A. No head of the table has a `CURRENT`
    receipt and a stamp that names the content commit.
  - What a closed head of D can meet is `CLOSE=1`, by the residue rule applied to the
    receipt. The difference from A is the last column of the choices table: at D's closed head
    something was compared, up to the receipt's commit.
  - The steps printed for an imported receipt say to commit it together with the rewritten
    paragraph "State of this tree". A receipt committed with any other path is `STALE` on its
    own commit and is not residue (the row `receipt_committed_with_a_document`). An order that
    keeps the receipt alone: rewrite the paragraph first, in a commit of its own, attest on
    that commit, and commit the receipt alone. The test that pins the paragraph then fails on
    the one commit between them. Which of the two the owner prefers is part of choosing D; the
    steps below are not rewritten here.
  - After D, a later integration on a machine without the directory is refused by `CLOSE=1`
    until a new receipt is taken or an absence record is taken on top (the row
    `stale_receipt_then_absence_record`, a declared limit: what entered between the two
    commits was searched for a canary and compared with nothing).

A stricter A is available and was not taken, because each would refuse a close that
`scripts/ci_record_close.py` can legitimately make: a bound on the number of close commits (a
close is made again when a run is retaken), and holding the status block and the run record's
rendering inside this script (they are generated by scripts the record does not hash). The
owner may ask for either; the first is one comparison in `_shape_reasons`, the second means
hashing `scripts/ci_runs_status.py` and `scripts/check_ci_workflow.py` into the record, which
changes its schema and rule 19 of the registered-boundary gate.

What would reverse A: a close that needs a fifth file after the record (the residue list is
then extended in the script and in `ci_record_close.py` together, and the test that holds them
equal says so), or the first receipt, after which the record is superseded.

**`CLOSE=1` is a rule for a machine without `docs/private/` (D209).** `make privacy-record-absence`
refuses to write a record where the directory exists, since that machine can run the comparison.
Until D209 the check did not: on such a machine `CLOSE=1` passed on another machine's record with
a note, and this run's gate and canary search of the close residue stood in for a comparison the
machine could have run. It now fails there and names `make privacy-attest`; with a receipt in the
tree the receipt governs and nothing is asked of the record, as before. `FRESH=1` and the plain
status are unchanged. This is a refusal on the presence of the directory. It reads nothing in it,
and no content comparison has run on any machine.

### The close order at a red head

The thirteenth integrated head was red on GitHub. It held the absence record of the close
before it, `FRESH=1` and `CLOSE=1` both refused there, and nothing in the tree said whether
those refusals were the order's or a finding (that wave's verifier, B2 and N2). The rule above
reads git, and git does not hold how a hosted run ended; `docs/CLOSE-RUNS.md` places the runs
of a close and asks nothing of the two privacy statements. `scripts/privacy_close_order.py`
holds the two together. It changes neither requirement and edits none of the four scripts a
record hashes. It moves no evidence about the private text: no content comparison has run on
any machine, and nothing here simulates one.

**Positions.** The position of a head is read from the commits after its newest statement,
the absence record or the receipt, whichever was committed later (`position_at`, from
committed objects alone):

| position | the commits after the statement's own | `FRESH=1` | `CLOSE=1` |
|---|---|---|---|
| `no-statement` | neither file is in the tree | refuses | refuses |
| `statement-taken` | none: step 2 | passes | passes |
| `candidate` | the stamp alone: step 3, the head whose run must end green | refuses | passes |
| `closing` | the stamp, then a run record | refuses | passes |
| `closed-shape` | the stamp, a run record, the stamp: what step 4 leaves | refuses | passes |
| `residue-out-of-order` | only what a close writes, in another order | refuses | passes |
| `behind` | anything else, a merge included: step 1 again | refuses | refuses |

The two columns are of a machine without the directory and with no receipt that is `CURRENT`.
`make privacy-close-order-standing` prints the position of this head, how the committed run
record and the ledger of red runs say its run ended (or that no committed record lists one),
what the two requirements are expected to do, and the next step. With `VERIFY=1` it asks both
and exits 1 only when one does not do what the order expects at this position: a refusal at a
head that is `behind` is the order's and exits 0. With `CLOSED=1` it exits 1 unless the head is
`closed-shape`. It is offline, writes nothing, and reads nothing at `docs/private` beyond
whether something sits there, where both requirements refuse whatever the position.

**What a red head is, in this order.** Three kinds, each rehearsed:

- *A head pushed before the record.* `no-statement`, or `behind` on the record of the close
  before. Both requirements refuse, and the refusal is the order's: the next step is to finish
  what is not the close's, the red run in the ledger included, and then step 2. This is the
  thirteenth head, and a test holds that reading to the history: its record is the twelfth
  close's, and the commits since are merges and commits no close writes, with no record among
  them.
- *A candidate whose run ended red.* The stamp alone on the statement alone. `CLOSE=1` passes
  there, as it does when the run ended green or has not ended: the commits are the same.
  `CLOSE=1` is therefore not a statement that a head is closed, and at a `candidate` it is not
  to be read as one. The repair is a commit no close writes, which puts the statement
  `behind`; the statement is retaken on the repaired head.
- *A close made on a red candidate*, or before its run ended, or on a head never pushed. The
  model refuses each; `CLOSE=1` passes at the last head of each, which is `closed-shape`.
  What holds them is `make check-ci-record-close`, which reads the candidate's run in the run
  record. A closed head is `closed-shape` under `CLOSE=1` **and** that gate; neither alone.

**The model and the rehearsals.** `walk` takes a list of events (commits: `content`, `merge`,
`record`, `attest`, `stamp`, `run-record`; and `push`, `run-red`, `run-green`, which no commit
holds) and says, for every commit, the state the plain command prints, what `REQUIRE=1`,
`FRESH=1` and `CLOSE=1` do, whether the stamp names the content commit, and the position. It
refuses a run record on a head that is not a pushed candidate whose run ended green. `make
privacy-close-order` makes each listed execution commit by commit in a scratch repository,
asks this tree's rule at every commit, and writes `docs/PRIVACY-CLOSE-ORDER.json` and
`docs/PRIVACY-CLOSE-ORDER.md`: every answer beside the model's, the orders the model refuses
with what `CLOSE=1` does at their last head, and the counts, which are the report's and are
not typed here. `make check-privacy-close-order` and `tests/test_privacy_close_order_red.py`
regenerate it and compare; the test also breaks the model's residue rule and requires a
rehearsal to disagree, and walks every short order after a red candidate to show that none
ends closed without a new statement and a green run after it.

**A receipt at a red head.** The executions with `attest` use two scratch machines: one holds
a `docs/private/` of synthetic words drawn at run time and attests, the other never holds the
directory, imports the receipt and is the one asked. A receipt's red candidate is repaired
either by a new receipt of the repaired head or by an absence record on it; the second passes
`CLOSE=1` with the repair searched for a canary and compared with nothing (a declared limit,
`stale_receipt_then_absence_record`). The rehearsals also show that the two files are not
treated alike on one head: a receipt committed on top of a record is `CURRENT` and governs,
while a record committed on top of a receipt puts the receipt `STALE` on that commit, since
the record's file is a public path the comparison did not read. `REQUIRE=1` then fails at a
head where `FRESH=1` passes. An owner who takes the first receipt and wants `REQUIRE=1` to
hold on the commit that carries it takes no absence record on top.

**Limits.** How a run ended is typed into each execution; no scratch repository has a hosted
run, and `make check-ci-record-close` is named as what holds three refused orders without
being run in one. The model has one line of history. `privacy-close-order-standing` places a
head by the form of the statement and its place in history; validating the statement is
`make check-privacy-receipt`'s. Neither command is in `make validate`.

### Importing a receipt

The owner's steps below assume the receipt is committed on the owner's machine. When it is
taken there and carried to another clone as a file, `make privacy-import-receipt RECEIPT=<file>`
places it. Before anything is written it requires:

- a regular file, not a symlink, not under `docs/private/`, no larger than `MAX_IMPORT_BYTES`,
  UTF-8 JSON, with no string of the canary's shape;
- not an absence record;
- the receipt's schema and the exact bytes `attest` writes;
- everything `check-privacy-compare` requires of a receipt in the tree (section 2), including a
  commit this clone holds that is an ancestor of `HEAD`; where the operator's key is present,
  the keyed commitment;
- if the tree already holds a receipt: that it is valid, that the new receipt's commit includes
  its commit, and for the same commit that the new one is not earlier. A receipt is never
  replaced by one for an earlier commit.

On a history with merges these rules give the following, and the controls below require each.
A receipt taken on a branch is refused while `HEAD` does not include that branch. After the
merge it is placed, and it is `STALE` for the merged tree unless the merged tree is the branch
tip's tree byte for byte (a merge commit onto a line that had not moved): currentness is of
the tree, not of the commit. A receipt of a second merged branch may not replace the first's,
in either order, since neither tip includes the other; the receipt that may replace both is
one taken on a commit that includes both, the merge or a descendant. The owner's receipt for
an integrated head is therefore taken on the integrated head.

A refusal writes nothing and leaves the receipt in the tree as it was. An import prints how
many public paths changed since the receipt's commit; `check-privacy-receipt` then lists them
under `STALE`. `DRY=1` validates and writes nothing. The import does not edit this document: the
paragraph "State of this tree" is rewritten by hand in the commit that carries the receipt, and
the test that pins it fails until it is.

### Controls

`make privacy-receipt-controls` (any clone) builds two pairs of scratch repositories, each an
operator with a `docs/private/` holding one synthetic sentence and a full clone without it, and
requires each of these. The second pair has a main line and two branches, `side-a` and
`side-b`, which the clone merges one after the other; the last seven rows are run there.
`record-absence` runs all of them and writes their results into the record.

| control | what must happen |
|---|---|
| `attest_refused_where_private_absent` | the clone cannot take a receipt |
| `absence_refused_where_private_exists` | the operator cannot record absence |
| `honest_absence_accepted` | the clone's record is valid and the state is `ABSENCE-RECORDED` |
| `absence_never_current` | that state fails `REQUIRE=1` |
| `absence_with_comparison_claim_refused` | the same record with `comparison_ran` true is refused |
| `absence_offered_as_receipt_refused` | the record is refused by the import |
| `honest_receipt_imported` | the operator's receipt is imported on the clone, the state is `CURRENT`, and the clone says the keyed commitment was not verified |
| `vacuous_receipt_refused` | the receipt edited to say the directory was absent is refused |
| `foreign_commit_receipt_refused` | the receipt edited to name a commit the clone does not hold is refused |
| `tampered_receipt_refused_by_key_holder` | the receipt with one count changed is refused on the operator's machine |
| `rollback_refused` | after a second receipt for a later commit is imported, the first is refused and the second stays |
| `no_content_printed` | no message printed along the way, in either pair, carries a word of the synthetic sentence |
| `absence_of_this_tree_accepted_where_required` | a record just taken on the clone's main is of this tree and passes `FRESH=1` |
| `absence_from_unmerged_branch_refused` | a record taken on `side-a`, placed in main before main includes `side-a`, is an invalid record |
| `unmerged_branch_receipt_refused` | the receipt of `side-a`'s tip is refused by the import while main does not include it, and nothing is written |
| `absence_behind_after_merge_refused_where_required` | after main merges `side-a`, the record of main is still valid, counts one merge and at least one path and blob, and fails `FRESH=1` with that one finding |
| `receipt_from_before_merge_never_current` | the receipt of `side-a`'s tip is now placed, the state is `STALE`, the path main added is listed, and `REQUIRE=1` fails |
| `sibling_branch_receipt_refused_after_merge` | after main merges `side-b`, the receipt of `side-b`'s tip is refused as a rollback and `side-a`'s stays |
| `merged_head_receipt_imported` | the operator's receipt of the merged head replaces it and the state is `CURRENT` |

A control is held to the code it is about. One test takes a check out at a time (the ancestry
test, the count of changed paths, the list of what a receipt does not cover) and requires the
controls about it to report `FAILED`; with a failed control `record-absence` writes nothing.

The synthetic sentence is built at run time with a random suffix on each word. The scratch
repositories carry the scripts, and a sentence typed in one of them is found there by the
comparison under test; the first draft of the controls failed for that reason.

## The two commitments, and what a clone cannot know

A receipt is the statement of whoever held `docs/private/`. A clone without the directory can
check that the receipt is well formed and bound to this history. It cannot check that the
comparison ran. Anyone who can push can type a receipt that passes every check above on such a
clone. That is published as the limit of the design, and `check` prints on every such clone
that the keyed commitment was not verified.

The operator's machine can tell. `attest` creates a random key at
`docs/private/.privacy-compare-key` on first use and writes into the receipt an HMAC of the
receipt's other fields under it. `check`, where that key exists, recomputes it and refuses a
receipt this machine did not write. The second commitment is an HMAC, under the same key, over
the digests of the private lines compared. Without the key it reveals nothing about them. With
it, `check` on the operator's machine reports `STALE` when the notes have changed since the
receipt. What the pair does publish: whether two receipts were taken over the same private
text by the same key.

## What stays open

- **An absence record is not evidence about the private text.** It says a machine without the
  directory searched for canaries and ran the gate's structural checks. It cannot be verified
  beyond its form and its binding to a commit, and the machine that wrote it is not identified.
- **A record that is of this tree is as weak as one that is behind.** `FRESH=1` holds a date.
  It moves no evidence about the private text, and nothing that reads the repository's state
  may count it as a comparison. The untracked-file count follows git's ignore rules, so a file
  git ignores is not in it.
- **At a closed head the record is one step short of the tree.** `CLOSE=1` covers the close's
  own files with a gate and a canary search run by whoever runs the check; that run is written
  nowhere, and the record's date is the record's commit's. The residue rule knows the four
  files a close writes today and the shape of a close as `scripts/ci_record_close.py` makes
  it; it does not check that the run record's content is what GitHub served. The close
  controls are not in the record's `controls` block. The attacks the rule still lets through
  are listed, with what holds each instead or that nothing does, in
  `docs/PRIVACY-CLOSE-ATTACKS.md`; the attacks tried are the ones in that file and no claim is
  made that they are all there are.
- **What reads a closed head is one run on one machine.** The environment refusal lists the
  variables it knows; the search of names and commit objects reads what a ref of this clone
  reaches; a `docs/private` in a second clone on the same disk is not seen. Each is a row of
  the report that still passes.
- **The merge controls are scratch histories of three commits and two merges.** They show the
  ancestry rules on that shape. An octopus merge, a rebase and a squash were not built; a
  squash or a rewrite removes the record's commit from history and the record is then invalid,
  as before.
- **The import was exercised on scratch receipts only.** No real receipt exists to import. A
  receipt typed by someone without the key passes the import on a clone without the key, as it
  passes `check`; one test shows this and shows the operator's machine refusing the same file.
- **No receipt exists yet.** Everything above is tested on scratch repositories with synthetic
  private text. The real directory has not been compared under this protocol. Until the owner
  runs it, the state is `UNATTESTED`, and the sentence "the content comparison had nothing to
  compare" remains true of every machine but the owner's.
- **Forgery on a clone without the key**, as above.
- **Paraphrase.** A private sentence reworded so that no run of `SHINGLE_WORDS` words survives
  passes both rules. So does a quoted fragment shorter than the window or, joined, shorter
  than the gate's line threshold.
- **Direction.** A sentence a private note quotes from a public file is a finding, as in the
  gate. The longer the notes quote the repository, the more the word-run rule reports; the
  remedy is to reword the note, and the window may be widened up to `SHINGLE_WORDS_MAX`, which
  the receipt records.
- **In history, a private line quoted inside a longer public line** is caught by the word-run
  rule only if it has at least `SHINGLE_WORDS` words. In the work tree the gate's own
  substring rule also applies.
- **Non-text.** The comparison reads UTF-8 text. The canary search reads bytes, but a
  compressed or encoded copy (a PDF stream, a zip, base64) hides a canary too.
- **Reachable history in this clone**, as for the gate: a branch deleted locally and alive on
  a remote or a fork is not read.
- **A canary proves a copy, not its absence.** No canary found means no file was copied with
  its canary line, and only for files that were planted.
- **Nothing here performs or fetches an upload.** `AGENTS.md` rule 5's last sentence is still
  a step someone takes against what was uploaded. Section 3 gives that step a command; it does
  not download anything and no download has been scanned.

## The first-comparison path, rehearsed end to end

The sections above define the pieces; `docs/PRIVACY-COMPARISON-PATH.md` rehearses them as one
operator path. `make privacy-comparison-path` builds scratch repositories only: one scratch
operator holds synthetic private sentences and synthetic canaries, and the shared clones never
hold the directory. It runs the operator-facing commands rather than only their Python
functions: planting, attestation, accidental `git add -A`, courier import with its dry run,
operator commit and pull, a schema-valid forged receipt, a clean and a contaminated published
tree, and planted verbatim, reflowed and canary-carrying leaks.
`make check-privacy-comparison-path` regenerates the report and compares it byte for byte; the
test of the same name holds it.

The rehearsal adds three things the piecemeal controls did not make one path of. It scans the
receipt, shared work trees, ref names, reachable objects and captured command output for the
random synthetic token, the random private file name, every synthetic canary value and the HMAC
key; it shows the exact attestation boundary in one run, because the keyless clone accepts the
forged schema-valid receipt only as unverifiable while the key holder refuses it; and it puts
the receipt-state paragraph's circularity next to the two orderings a scratch repository can
actually reach. It does not choose the paragraph's wording, does not relax the test that pins
it, and does not make any claim about the real `docs/private/`: no real private file is read
and no true content comparison has run here. The lane that added it changed no measurement,
sample, label, prompt, statistic or stopping rule, claimed no decision number and left
`docs/DECISIONS.md` untouched; the entry is the integration's to number.

## Owner's steps

On the machine that holds `docs/private/`, at the commit to be published, with a full clone:

```bash
make privacy-plant PER_FILE=1        # once; again after adding notes
make privacy-attest                  # refuses and lists locations, or writes the receipt
git add docs/PRIVACY-COMPARE.json && git commit -m "privacy comparison receipt"
make check-privacy-compare REQUIRE=1 # CURRENT, keyed commitment verified
```

If the receipt is carried to another clone instead of being pushed from the owner's machine,
that clone runs, at a `HEAD` that includes the receipt's commit:

```bash
make privacy-import-receipt RECEIPT=<file> DRY=1   # what would be refused, and what is uncompared
make privacy-import-receipt RECEIPT=<file>
git add docs/PRIVACY-COMPARE.json docs/PRIVACY-COMPARE.md && git commit -m "privacy comparison receipt (imported)"
make check-privacy-receipt                         # STALE or CURRENT; keyed commitment not verified here
```

After the first receipt is committed, the paragraph "State of this tree" above is rewritten in
the same commit; the test that pins it says so.
