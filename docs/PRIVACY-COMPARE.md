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
retaken by the same command at the close of an integration, where `make check-privacy-receipt
FRESH=1` fails until it is; between closes it is left as the dated statement it is. Retaken or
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
of schema `/1`, or when the record is behind, and it names the counts. Where a receipt is in the tree the receipt governs and
nothing is asked of the record. It is not part of `make validate`, and cannot be: the commit
after the record's own puts the record behind, so the requirement holds only at a close, at
which the record is retaken and committed alone as the last commit but the snapshots that name
`HEAD`. What this run of the command searched is this tree and this history; what the record's
machine searched stopped at the record's commit.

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
