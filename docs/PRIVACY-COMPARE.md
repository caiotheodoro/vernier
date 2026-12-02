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

## State of this tree

No receipt is committed. `make check-privacy-compare` prints `UNATTESTED`: no comparison of
`docs/private/` with any commit of this history is recorded in the repository. The machine this
protocol was written on does not hold `docs/private/`, so no receipt could be taken there, and
none was simulated. The first receipt is the owner's step (below). A test fails if this
paragraph and the presence of `docs/PRIVACY-COMPARE.json` disagree.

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

After the first receipt is committed, the paragraph "State of this tree" above is rewritten in
the same commit; the test that pins it says so.
