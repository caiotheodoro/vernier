# The paper read by eye: defect list and rebuild runbook

What a read of every page of the paper found, what was corrected, what was left, and the exact
steps that rebuild `docs/PAPER-RC.{json,md}` on a later head. Decision entry: D163 in
`docs/DECISIONS.md`. The seventh-wave verifier's nonblocking items 2 (the release candidate
record described the paper before D158) and 4 (the paper line "an independent open-weights
judge") are what this answers.

No number in this file is a result. `docs/PAPER-READ-COVERAGE.md` (generated) says which page
of the present candidate has been read at reading size by which read, that every reader so far
is a program, and which of the defects listed here a program can decide. Four reads are recorded, a fifth of the five pages the last corrections changed, and the read of the merged paper on the candidate `7605de7` (D193, "Fifth read" below);
the third and later have their own sections at the end. Down to the runbook, the file is
the first read (D163): its page numbers are PDF pages of the candidate `d90dbcc`, which
`docs/PAPER-RC.md` recorded then, and its line numbers are of `paper/vernier.tex` at that
candidate. The last section is the second read (D175), of the candidate `2995d29` that
`docs/PAPER-RC.md` records now, with its own page numbers and what integration has to retake.

## What was read, and how

1. The paper was built at the seventh integrated head (`make paper-source`; 25 pages under
   tectonic and under pdfTeX from the shipped `.bbl`). Its text was extracted with
   `pdftotext -layout` and all 25 pages were read word by word, including every table, caption,
   appendix and reference. Pages 1 to 8 of that build were drawn at 110 dpi and looked at.
2. The corrections below were made, the stamp retaken (D111) and the paper rebuilt. The rebuilt
   PDF is byte for byte the candidate PDF (`cmp`). A program compared the two builds page by
   page with the stamp removed and whitespace folded: pages 6, 7, 12, 15, 16 and 21 differ, the
   other 19 do not, and no page break moved.
3. On the candidate PDF: the six changed pages were read again as printed and drawn two to a
   sheet at 100 dpi; pages 9 to 12, 15 to 18, 21 and 22 were looked at at that size; pages 1 to
   5, 8, 13, 14, 19, 20 and 23 to 25 were looked at only in reduced contact sheets, which show
   layout (text outside the block, clipped tables, blank pages, footer) and not words. Their
   words are the first build's, which the comparison in step 2 holds equal.

What the read was not: a check of any number against its artifact beyond the cross-reading
listed under "Read and found consistent" (that is `scripts/check_prose_figures.py`'s job, and
it passes); a second person's read; a read of the references against their sources.

## Found and corrected

| # | Page | Line | Was | Now | Why |
|---|---|---|---|---|---|
| C1 | 15 | 847 | "Re-running an independent open-weights judge costs" | "a self-hosted open-weights judge" | D158 removed "independent" for the open judge from three result sentences and kept this one as being about who runs it. A reader cannot tell; "self-hosted" says who runs it and is the word the introduction already uses. |
| C2 | 16 | 898 | conclusion: the asymmetry is "corroborated by an open-weights judge across both tasks" | "that an open-weights judge also shows on the same frames on both tasks (not independent evidence, §4)" | The abstract and §4 say the second judge is scored on the same frames against the same rater and adds no second sample. "Corroborated" claimed what they disclaim. |
| C3 | 7 | 470 | the vendor arm collapses the iid unlabelled variance term "to under 1% of total variance" | "under 2%" | Table 16, which the sentence cites, prints a gold share below 99% for both EPIC-KITCHENS-100 vendor rows, so the unlabelled share is above 1% there. The sentence was false for two of six rows. |
| C4 | 21 | 1084 | Table 16 caption: "from 20–45% to under 1%" | "to under 2%" | Same table, same two rows. |
| C5 | 6 | 428 | "untagged scenes where the model hallucinates a hand or active task" | "where the judge reports a hand or an active task that the rater did not" | The paragraph before it says the data cannot tell a common judge error from a rater error. "Hallucinates" decided it. |
| C6 | 12 | 705 | "On both releases a year apart" | "On both releases" | No committed file dates the two releases a year apart; `docs/UPSTREAM-FINDINGS.md` dates the commits it quotes from both repositories in late 2025. |

`tests/test_paper_eye_read_wording.py` holds each: C3 and C4 against the cells of
`paper/generated/ppi_variance.tex` (the bound must be above the largest vendor share and by
less than one point, and the caption's range must be the open rows' rounded extremes), C1 and
C2 by phrase, C5 and C6 by absence. No test was loosened;
`tests/test_judge_error_dependence_posthoc.py` passes unchanged.

## Found and left

| # | Page | Where | What | Why left |
|---|---|---|---|---|
| L1 | 6 | line 381 | "all 2 of the open judge's under-calls are among the vendor's": a count macro where "both" would read better. | `tests/test_judge_error_dependence_posthoc.py` holds the sentence to the macro so that it moves with the artifact. Typing "both" would be a transcribed number. |
| L2 | 6 | "Dropping the fastest labels removes one manipulation under-call in each model, so the reported rate asymmetry is not an artifact of the second batch." | The conclusion is about the second batch; the premise is about fast labels. Table 3's first-batch rows are the support and the sentence does not point at them. | Rewording a result sentence is an author's edit, not a small one. |
| L3 | 3, 4, 7, 16, 21 | running header | The header prints the last section begun on the page, so page 3 (which opens in §1 and §2) is headed by its last heading and page 4, mostly §3, is headed §4. | LaTeX's `\rightmark` convention; consistent throughout. |
| L4 | 8, 10, 12 | floats | Tables 3 and 4 sit at the top of page 8 before their discussion ends on page 7; Table 6 at the top of page 10 above the tail of §5; Figure 4 and Table 7 at the top of page 12 above the end of §6. | D146 recorded the same class. Each float is within a page of its first reference. |
| L5 | 9, 11 | Figures 2 and 3 | Legend markers are small; the forest plot's open and filled circles are hard to tell apart at print size. | D146 recorded it. The captions say which is which. |
| L6 | 16, 19, 20, 25 | white space | Page 16 holds the end of §9 and the conclusion and is about two fifths full; page 19 (Appendix B) about one third; page 20 about half; page 25 ends the references near mid-page. | The paper is 25 pages against the previous candidate's 24. Closing the gap is a layout pass with its own read. |
| L7 | 21 | Tables 4, 15 and 16 | Table 15 orders corpora Egocentric-10K, Ego4D, EPIC-KITCHENS-100; Tables 4 and 16 order them Egocentric-10K, EPIC-KITCHENS-100, Ego4D. | Generated (`scripts/export_paper_tables.py`); cosmetic, and changing a generator moves a generated file other gates hash. |
| L8 | 22 | Table 18 | The row for the running-text macros breaks one path after `data/` across two lines. | D154 recorded it. The path is legible. |
| L9 | 23 | header | "References" is the running header over Table 19, which belongs to Appendix G. | D139 and D146 recorded it. |
| L10 | 17 | Table 10 | H8 is listed before H1. | It is the order of the generated ledger; the table says which rows are registered. |
| L11 | 15 | §9 | "an earlier informal writeup" is linked; `docs/WRITEUP.md` lines 60 and 155, `docs/blog-vernier.md` lines 20, 66 and 79 and `space/README.md` line 27 still say "independent judge" and (the blog, the writeup) "a year apart". | Owner items in D161. Not paper pages; the paper's own sentence on the published copies already says they are of an earlier version. |

## Read and found consistent

The abstract, introduction and conclusion against Tables 1, 4, 5, 6, 7 and 12; the batch
sensitivity sentence against Table 3; "understate width by" against the design effects of
Table 6; the conclusion's additional gold labels against the per-arm requirements of Table 7
and the gold sizes of Table 4; every "Appendix X" and "§n" reference against the page it
lands on; the appendix index against the headings; the footer stamp, card digest and page
number on all 25 pages; no "??" anywhere; no table or line outside the text block; the
radical in the Model 2 heading on page 11 and the indentation of Table 10 on page 17, which
the extracted text garbles, print correctly.

## Rebuilding the record: the runbook

The record is of one commit. It goes stale when anything under `paper/` other than
`paper/generated/provenance.tex`, or `MEASUREMENT_CARD.json`, `CITATION.cff` or
`.zenodo.json`, differs between that commit and HEAD (`make check-paper-rc-status`, in
`make validate`, says so in `docs/HANDOFF.md` and fails if the block there is not what the
tree implies). **If integration merges nothing that touches those paths, the record written
here stands and only step 8 applies.**

Needs: Python 3.11 or later with the `dev`, `stats`, `data` and `judges` extras from
`constraints.txt`; `tectonic` 0.15.0; poppler (`pdftotext`, `pdfinfo`, `pdffonts`,
`pdftoppm`); `pdflatex` for the second engine. Each numbered step is one command or one
commit. Steps 1 to 6 take under two minutes on this machine.

0. All paper content is committed. Call that commit **C**. `git status --short` prints nothing.
1. `make paper-tables`. If it changes anything other than `paper/generated/provenance.tex`,
   a generated table was stale: commit those files as content (a new **C**) and repeat.
2. Commit `paper/generated/provenance.tex` alone: `paper: build stamp names the content
   commit <C> (D111)`. Call this commit **S**. It is the candidate.
3. `make check-paper-stamp` and `make check-release-metadata` must both pass at **S**.
   `make paper-rc` refuses otherwise. If release metadata fails because
   `docs/AVAILABILITY.json` is behind `space/public/data/stats.json` or the publish plan:
   `make space-stats`, commit, push, `make hf-plan` if a shipped file changed,
   `make availability` (network, read-only), commit, and go back to step 1, because the
   content commit moved. D154 gives the order it followed.
4. `make paper-rc` with no `READ`. It runs `make paper-source`, reads the PDF and writes
   `docs/PAPER-RC.{json,md}` and the status block in `docs/HANDOFF.md`. It refuses a dirty
   tree, a stamp that is not **C**, an unembedded font, a page without the stamp, an
   unresolved reference, an appendix index or provenance page number that is wrong, or a
   printed digest that is not the committed file's. `make release` before it is optional;
   without it the record says no bundles were built.
5. Read the pages. The PDF is `paper/dist/vernier-paper-source-<version>-<S>.pdf`.

   ```
   mkdir -p scratch/read && pdftoppm -r 110 -png paper/dist/vernier-paper-source-*-<S>.pdf scratch/read/p
   pdftotext -layout paper/dist/vernier-paper-source-*-<S>.pdf scratch/read/all.txt
   ```

   What need not be reread: a page whose `inspection.pages[].text_sha256` in the new
   `docs/PAPER-RC.json` equals the one in the record this branch commits (`git show
   <this branch's head>:docs/PAPER-RC.json`) prints the same words as the page read here;
   the digest leaves out the stamp and folds whitespace. Every other page is read as
   printed, and every page is looked at for layout. The table above ("Found and left") is the
   list to look for again.
6. Write the decision entry that holds the read. It must contain the candidate commit **S**
   as at least its first seven hex digits, or `make check-paper-rc` and
   `make check-paper-rc-status` fail (D146). Then `make paper-rc-read READ=Dnnn`: offline, it
   sets the entry on the record and rerenders; it refuses an entry that does not exist or
   does not name **S**.
7. Commit `docs/PAPER-RC.json`, `docs/PAPER-RC.md`, `docs/HANDOFF.md`, the entry, and
   `space/public/data/stats.json` after `make space-stats` (the entry changes the decision
   count). None of these is under `paper/`, so the record stays current.
   `make check-paper-rc` and `make check-paper-rc-status` pass.
   That commit is a content commit, so `make check-paper-stamp` now fails: run
   `make paper-tables` and commit the stamp alone once more (D111). The stamp file is the one
   path under `paper/` the record does not count, so the record is still current; the footer
   of a PDF built at that head names the record's commit and not the candidate's content
   commit, and the candidate remains **S**. Every later commit on the branch needs the same
   closing stamp commit, so make it the last thing done.
8. If only the entry's number changes at integration: renumber the heading, keep the commit
   in its text, `make paper-rc-read READ=<new number>`, `make space-stats`, commit.

What the rebuild does not do: tag, deposit, upload, rename the version, or retake
`docs/AVAILABILITY.{json,md}`, `docs/CI-RUNS.{json,md}` or the waiver rehearsal. Those are
dated observations of a pushed head and are the integration's to retake on the final one.

## Second read (D175): the candidate `2995d29`

The eighth integration merged D162's paragraphs into the paper after the first read, so the
record of `d90dbcc` went stale (the eighth-wave verifier's nonblocking item 1). This is the
read of the paper at the eighth integrated head and the rebuild of the record on it. Page
numbers below are PDF pages of the candidate `2995d2969f1f71f08be2eca08a2afe87a0bfd918`; line numbers are of
`paper/vernier.tex` at that commit.

### What was read, and how

1. The previous candidate was rebuilt from `d90dbcc` in a scratch worktree
   (`make paper-source`); its PDF has the SHA-256 the previous record names, so the comparison
   below is against the file the first read was of.
2. The paper was built at the eighth integrated head `7a4da8d`. A program compared its page
   text digests with the previous record's: pages 6 to 16 and 23 differ, the other 13 do not.
   D162 added a passage to page 6 and one to page 8 and replaced the recommendation sentence
   on page 15; the passages moved every page break from 6 to 16; page 23 is the digest table,
   where the size and digest of `data/judge_error_dependence_posthoc.json` changed.
3. All 25 pages of that build were read word by word in the extracted text
   (`pdftotext -layout`), tables, captions, appendices and references included, the 13
   unchanged pages too. Pages 6 to 16, 22 and 23 were drawn at 110 dpi and looked at one to a
   sheet at full size. Pages 1 to 5, 17 to 21, 24 and 25 were looked at two to a sheet, reduced
   to about 70%: the layout is visible and the words are not comfortably legible. Pages 19, 20,
   24 and 25 have been looked at at reading size in neither read.
4. The correction below was made, the stamp retaken and the candidate built. A program compared
   the candidate with the build of step 2, page by page: the text differs on page 6 only, and
   the pixels at 100 dpi differ on page 6, on the line of page 16 that prints the commit, and
   in the footer stamp of every page. No page break moved. Page 6 of the candidate was read
   again as printed, at full size.

What it was not: what the first read was not. One reader, one session, and a reader that is
the same kind of program that wrote most of the text.

### Found and corrected

| # | Page | Line | Was | Now | Why |
|---|---|---|---|---|---|
| N1 | 6 | 387 | "The $p$-values are raw and the file holds 8 such tests" | "the result file behind them holds 8 such tests" | No file had been named. The paragraph names `data/judge_error_dependence_posthoc.json` twelve printed lines later. The count is the macro it was. |

`tests/test_paper_eye_read_wording.py` holds it: in that paragraph "the file" may not stand
before the path. The test fails on the sentence as it was.

### Read against the tables and found consistent

D162's two passages against `paper/generated/macros.tex` (every number in them is a macro);
the batch paragraph against Tables 3 and 12; the per-corpus sentence of §4 and the H5
sentences of §7 against Table 14; the probe's per-class counts against its fidelity; the
coverage paragraph against every cell of Table 13 it quotes; the interval widths of §6 against
the design effects of Table 6 and the ranges of Table 17; the Model 1 and Model 2 bullets and
the abstract's ranges against Table 7; the caption of Table 16 against its rows; the
conclusion's additional gold labels against Tables 4 and 7; the "(Cited on p.)" notes of
references 3, 6, 8, 15, 16 and 22 against the pages; no "??"; the footer on all 25 pages. The
arithmetic was done by the reader from the printed cells, not by a program, and is not a
check against the artifacts (`scripts/check_prose_figures.py` is, and passes).

### The first read's list, on this candidate

| # | Still there | Where now |
|---|---|---|
| L1 | yes | page 6 |
| L2 | yes | page 7 |
| L3 | yes | pages 3, 4, 7, 12, 20, 21 |
| L4 | yes | Figure 1 and Table 2 at the top of page 7 inside the batch paragraph; Tables 3 and 4 at the top of page 8; Figure 2 and Table 5 at the top of page 9 inside a sentence; Table 6 at the top of page 10; Figure 3 at the top of page 11; Figure 4 and Table 7 at the top of page 12 |
| L5 | yes | pages 9 and 11 |
| L6 | yes | page 16 a little under half full; page 19 about one third; page 22 ends about a fifth short; page 25 ends near mid-page. Page 20 is now full. Still 25 pages |
| L7 | yes | pages 8 and 21 |
| L8 | yes | page 22 |
| L9 | yes | page 23 |
| L10 | yes | page 17 |
| L11 | yes | page 16; the other documents were not reread |

### Found and left, new

| # | Page | Where | What | Why left |
|---|---|---|---|---|
| L12 | 11, 12 | Model 1 bullet | The bullet begins at the foot of page 11 and resumes on page 12 below Figure 4 and Table 7, which report its result before the bullet has finished stating the model. | Float placement, as L4. Moving it is a layout pass with its own read. |
| L13 | 12 | Model 2 bullet | "by $\sqrt{1.291} = 1.136$, the largest worker-level active-manipulation design effect we measured": the apposition is to 1.291 and stands next to 1.136. | A result sentence; Table 6 and Table 7 print the design effect as 1.29. |
| L14 | 12 | Figure 4 | The label "no lead" over the zero line is set lower than "corrected" and "published" beside it. | Generated figure (`scripts/export_paper_tables.py`); cosmetic. |
| L15 | 12, 20, 21 | running header | Page 12 is headed §7 and holds the end of §6 and two lines of §7; page 20 is headed Appendix C and holds C and D; page 21 is headed E and holds E, F and the start of G. | L3's cause. |
| L16 | 14 | Limitations, third bullet | "These tests were added post hoc and carry no multiplicity correction" is about the paired tests. §4 now reports a Holm correction for the dependence tests, and a reader may take the bullet to contradict it. | True as written; rewording a limitation is an author's edit. |

### What integration has to retake

The candidate is `2995d2969f1f71f08be2eca08a2afe87a0bfd918`. The record is current at the head of
`hillclimb/w9/vernier-paper-rc-current-eye-read` and stays current while nothing under
`paper/` other than `paper/generated/provenance.tex`, and none of `MEASUREMENT_CARD.json`,
`CITATION.cff` and `.zenodo.json`, changes. Python 3.11 with the repository's extras,
tectonic 0.15.0 and poppler are needed only for case B.

A. Nothing merged at integration touches those paths (the expected case).

1. Merge. If the entry is renumbered: change its heading, leave the commit in its text, then
   `make paper-rc-read READ=<new number>` and change the number where this file names it.
2. `make space-stats` (the decision count), `make paper-rc-status`, commit.
3. `make check-paper-rc` and `make check-paper-rc-status` must pass. The first prints the
   candidate above.
4. After the last content commit of the integration: `make paper-tables`, commit
   `paper/generated/provenance.tex` alone (`paper: build stamp names the content commit <C>
   (D111)`), `make check-paper-stamp`. The stamp file is not counted by the record.
5. The dated observations, in the order `make waiver-rehearsal-order` prints and with
   `make waiver-chain-status` saying what is behind: the waiver rehearsal (this entry is a
   later decision entry, so `make waiver-followup-check` is red until it is rerun, D156),
   `make hf-plan` and `make availability`, then push, then
   `make ci-record-close` for the pushed head. Step 4 is repeated last if any of these
   committed.

   `make check-release-metadata` passed at the candidate and fails at the head of this branch,
   by design: the entry changed the decision count in `space/public/data/stats.json`, a
   shipped file, and `docs/AVAILABILITY.json` compared the file as it was before. Every
   merged entry does the same, so the snapshot was left for the one retake on the final head.

B. Something merged touches those paths. The record is stale and `make check-paper-rc` says
which files moved. The runbook above applies from step 0, with one addition to its step 4:
`make paper-rc PREV=<the PDF of 2995d29>`, where that PDF is what `make paper-source` builds
in a checkout of that commit (SHA-256 in `docs/PAPER-RC.json`, `pdf.sha256`, as committed
here). The pages to reread are those whose text digest differs from this record's; the
lists above are what to look for again.

Not done by either case and not done here: a tag, a deposit, an upload, a version rename.

## Third read (D177): the candidate `71bfbc1`

The ninth integration merged D171's sentences into the paper after the second read, and D174
changed the description in `.zenodo.json`, so the record of `2995d29` went stale (D176). This
is the read of the pages that changed and the rebuild of the record, by case B above. Page
numbers are PDF pages of the candidate `71bfbc16076de8178504842b98839aaed421694f`.

### What was read, and how

1. The previous candidate's PDF was rebuilt from `2995d29` in a scratch worktree; its SHA-256
   is the `pdf.sha256` of the second read's record.
2. The candidate was built by `make paper-rc PREV=<that PDF>` at the stamp commit `71bfbc1`
   (the footer prints the content commit `3af869f14d6a`). By the record's page text digests,
   pages 6 to 16 and 23 differ from the second read's and the other thirteen do not.
3. A program compared the extracted text (`pdftotext -layout`) of the two PDFs page by page.
   New words are on page 6 (D171's sentences on the Holm families), on page 11 (the last two
   lines of the caption of Figure 3, the jackknife sentences after "within-worker dependence"
   and at the end of the second numbered finding) and on page 23 (the size and digest of
   `data/cluster_posthoc.json` and `data/judge_error_dependence_posthoc.json`). Every other
   differing line on pages 6 to 16 is a line that moved to or from a neighbouring page, or was
   broken at another word.
4. Pages 6 to 16 and 23 of the candidate were drawn at 110 dpi and each was looked at alone at
   full size and read as printed. The thirteen pages whose text digest is unchanged were not
   drawn or read again: what the second read says of them, and what it says it did not do on
   them, stands.
5. The numbers in the new sentences were read against the two result files by a program that
   prints their blocks (`holm_family_sensitivity`, `design_effect_interval`): 6 distinct of 8
   tests, 5 families with a correction, 0.035 to 0.106, below 0.05 in 2; worker intervals above
   1 in 6 and below 2 in 6 of 6 cells, limits 1.12 and 1.82, largest difference from the
   registered statistic 0.08; factory intervals above 1 in 6, above 2 in 3, above the worker
   interval in 5, lowest limit 1.32. The two digests printed on page 23 are the first sixteen
   hex digits of `sha256sum` of the committed files.

What it was not: a read of the whole paper, a second reader, or a reader of another kind than
the program that wrote most of the text.

### Found and corrected

Nothing. No file under `paper/` was edited for this read.

### The earlier lists, on this candidate, for the pages read

L1 (page 6), L2 (page 7), L5 (pages 9 and 11), L13 (page 12), L14 (page 12) and L16 (page 14)
are still there. L4: Tables 3 and 4 at the top of page 8, Figure 2 and Table 5 at the top of
page 9 inside a sentence, Table 6 at the top of page 10 above the tail of §5, and now Figure 3
at the top of page 11 inside the sentence that introduces it. L12 is unchanged: the Model 1
bullet begins on the last line of page 11 and resumes on page 12 below Figure 4 and Table 7.
L15 on page 12 is gone: the page is headed §6 and holds only §6. L6: page 16 is about three
quarters full. L11: the paper's sentence is on page 16; D174 has since changed the other
documents' wording, and they were not reread here. L3, L7, L8, L9 and L10 are on pages not
read here, except that page 23 is still headed "References" over Table 19 (L9).

### Found and left, new

| # | Page | Where | What | Why left |
|---|---|---|---|---|
| L17 | 6 | D171's sentence | "below the level in 2 of them": no level has been named in the section; 0.05 is meant. | A result sentence written by D171; the author's to word. |
| L18 | 11 | after "within-worker dependence" | "lie above 1 in 6 and below 2 in 6 of the 6 cells" reads as two different sixes. | Generated counts in a result sentence. |
| L19 | 11 | second numbered finding | "wholly above the worker interval in 5 (lowest limit 1.32)": the limit is the lowest factory limit over all six cells and stands next to the 5. | As L13. |
| L20 | 13 | top of page | Table 8 is set above the heading of §7, the section that introduces it. | Float placement, as L4. |
| L21 | 10, 11 | Table 6, Figure 3 | The factory design effects printed (2.41, 5.65, 2.85, 2.18, 3.95, 3.56) are the bootstrap's; the jackknife sentences are about the linearised values, which the paper does not print for the factory level. The text says "linearised" and gives the worker difference (0.08), not the factory one. | True as written; printing more is an author's choice. |

### What stays to retake

The record is current while nothing under `paper/` other than
`paper/generated/provenance.tex`, and none of `MEASUREMENT_CARD.json`, `CITATION.cff` and
`.zenodo.json`, changes. Cases A and B above apply to the next integration with `71bfbc1` in
place of `2995d29`.

## Fourth read (D183): the thirteen pages of `71bfbc1` not yet read at reading size

The ninth-wave verifier's nonblocking item 3: the third read took twelve pages of twenty-five,
pages 19, 20, 24 and 25 had no read at reading size, and L1 to L21 were open. The candidate is
the third read's, `71bfbc16076de8178504842b98839aaed421694f`; page numbers are its PDF pages.

### What was read, and how

1. The candidate was rebuilt in a scratch worktree at `71bfbc1` (`make paper-source`). The
   PDF's SHA-256 is the `pdf.sha256` of `docs/PAPER-RC.json`.
2. Pages 1 to 5, 17 to 22, 24 and 25 were drawn at 110 dpi (`pdftoppm -r 110 -png`) and each
   was looked at alone at full size and read as printed, beside its `pdftotext -layout` text.
   These are the thirteen pages the third read left to the second, which had seen 1 to 5, 17
   to 21, 24 and 25 reduced. Pages 6 to 16 and 23 were not read again.
3. On the pages read, the reader did the arithmetic of the printed cells: every net and every
   p of Table 12 from its two counts; the per-corpus rows of Table 12 against the off-diagonal
   cells of Table 14; the row sums of Table 14; the ternary and one-against-two counts of
   Table 1 against Table 14's cells; the gold shares of Table 16 from its two variances and its
   caption's ranges; the frame totals of Table 17's caption against clusters times mean size;
   the intervals of Table 15 against the "printed" column of Table 13; the sentences of page 5
   against Table 12. All agree to the precision printed.
4. `scripts/paper_read_coverage.py --measure` then did by program what a program can: the
   comparisons of Tables 12 and 14, every reference's "(Cited on p.)" note against the pages
   that cite it, the running header against the headings on each page, how full each page is,
   and where each float sits. `docs/PAPER-READ-COVERAGE.md` prints the outcomes.

What it was not: a person's read. The reader is a program of the kind that wrote most of the
text. With the third read, every page of this candidate has a program's read at reading size
and no page has a person's.

### Found and corrected

Nothing. No file under `paper/` was edited for this read.

### The earlier lists, on the pages read

L3: pages 3 and 4 (page 3 holds the end of §1, §2 and the start of §3 under "2 Related work";
page 4 is mostly §3 under §4's heading). L6: page 16 is 0.85 full by the measure, 17 0.83,
18 0.73, 19 0.45, 25 0.55. L7: still there (Table 15 against Table 16, page 21). L8: page 22.
L10: page 17. L15: pages 20 and 21. L11 is half gone: none of `docs/WRITEUP.md`,
`docs/blog-vernier.md` and `space/README.md` says "independent judge" now (D174); the writeup
and the blog still say "a year apart".

### Found and left, new

| # | Page | Where | What | Why left |
|---|---|---|---|---|
| L22 | 21 | Table 15 caption, Table 16 arm label | "N ≈ 140 unlabelled frames per corpus" and "open (N ≈ 140)" stand beside Table 16's own N column, which prints 137, 140 and 170 (Ego4D). | The label is generated and the caption typed to match it; changing the generator moves a hashed file. |
| L23 | 19 | Table 12 | p is printed to three decimals except where that would lose it (0.0039, 0.0078), so the column is ragged; a net of nought prints as "+0.0". | Generated; cosmetic. |
| L24 | 20 | Table 13 caption | "on 200,000 independent redraws at the gold and unlabelled sizes held" is hard to parse; §8 uses the same phrase. | Rewording a caption that states the simulation's design is the author's. |
| L25 | 17 | Table 10 | Thresholds are set "≥1 pp" in one row and "≥ 2", "≥ 5 pp" in others; "0.860 vs 0.887" has no stop where the text writes "vs.". | Generated; cosmetic. |
| L26 | 21 | Appendix G, first line | `scripts/export_paper_tables.py` is broken at its dot across two lines. | As L8. |
| L27 | 1 | abstract | "the count of over-call frames whose reversal would undo each is 1 on ≥1 hand and 1 on manipulation": two generated counts in a sentence that is hard to follow at first reading. | As L1: the counts are macros a test holds; the abstract is the author's to word. |
| L28 | 4, 7 | Figure 1 | First referred to on page 4 (the opening of §4) and set on page 7. The first read's reason for leaving L4, that each float is within a page of its first reference, does not hold for it. | Float placement, as L4. |

Also seen and not listed as defects: reference 15 prints "Ego4d" and reference 19 "inter-prompt"
after a question mark (the bibliography style lowercases titles); "Feng et al. [12] estimates"
on page 3 where the next such sentence has a plural verb; Table 11's last row lists what was
added outside the registration and does not name the jackknife intervals of §6, which the text
of §6 itself calls post hoc.

## The corrections after the fourth read (D184): five pages of the build at `c7ef255`

Made after D183, in a commit of their own (`f50f182`; the stamp commit is `c7ef255`). Each has
a test in `tests/test_paper_eye_read_wording.py`; no number, macro or generated file changed.

| # | Page | Was | Now |
|---|---|---|---|
| K1 | 3 | "Feng et al. [12] estimates judge true- and false-positive rates" | "estimate" |
| K2 (L16) | 14 | "These tests were added post hoc and carry no multiplicity correction." | "These paired tests were added post hoc …": the tests of net over-calling, and not those of §4 that carry a Holm correction. |
| K3 (L19) | 11 | "wholly above the worker interval in 5 (lowest limit 1.32)" | "… in 5; the lowest factory limit over the 6 cells is 1.32." The numbers are the same macros. |
| K4 | 18 | Table 11's row of what was added outside the registration did not name the jackknife intervals of §6. | "… evaluation cluster-sensitivity bounds and the jackknife intervals for the design effects (§6) …" |
| K5 | 24 | Reference 15 printed "Ego4d"; reference 19 "inter-prompt" after a question mark. | "Ego4D", "Inter-prompt" (`paper/refs.bib`). |

Tried and taken back: a rewording of L18 ("above 1 in 6 of the 6 cells and below 2 in 6 of
them") lengthened its paragraph by a line, which moved Table 7 from page 12 to page 13 and
changed thirteen pages. L18 stays as it was. L13 was reworded and taken back too: the sentence
is an anchored phrase of `scripts/check_prose_figures.py`, and the anchor was left alone.
L17 is left: naming the level needs a macro for the dependence file's `alpha`, which the
exporter does not emit.

With K1 to K5 the build differs from the candidate `71bfbc1` in the words of pages 3, 11, 14,
18 and 24 and in no other page (page text digests, computed with the record's own function
on the PDF `make paper-source` built at `c7ef255`). Those five pages were drawn at 110 dpi and
each was looked at alone at full size and read as printed, by the same program. No line moved
to another page; no float moved.

**No candidate record is of this build.** `docs/PAPER-RC.json` is still of `71bfbc1`, and
`docs/HANDOFF.md` says it is stale. It was not rebuilt here because the runbook's step 3 needs
`make check-release-metadata` to pass, and that needs `make availability`, a network snapshot
this lane did not take. `docs/PAPER-READ-COVERAGE.md` therefore still counts reads against
`71bfbc1`, and lists this read apart as one of words the record does not hold. When a record
of a later build is written (runbook above), the five digests in the ledger count for these
pages if their words are still the ones read, and the twenty other pages keep their reads on
the same condition.

## Fifth read (D193): pages 6 to 26 of the candidate `7605de7`

The tenth integration merged D181's and D182's paragraphs into the sections on judge error,
corrected prevalence and clustering after the fourth read, and the tenth-wave verifier found
that no read covered them and that the record was still of `71bfbc1` (its N4). The candidate
is `7605de7158890ede3d286e05a145c2706d453cbe`; page numbers are its PDF pages. Its PDF's
SHA-256 and page count are in `docs/PAPER-RC.md`.

### What was read, and how

1. The paper was built at the tenth integrated head (`make paper-source`). By page text digest
   it has the words D183 and D184 read on pages 1 to 5. Every later page differs from the
   candidate `71bfbc1` at the same page number: the merged paragraphs moved each page break
   and the paper gained a page.
2. The two sentences of "Found and corrected" below were changed and the paper built again.
   By page text digest that build differs from the head's on the two pages that hold them and
   on no other.
3. Pages 6 to 26 of that build were drawn at 110 dpi (`pdftoppm -r 110 -png`) and each was
   looked at alone at full size and read as printed; pages 6 to 13, which hold the merged
   paragraphs, beside their `pdftotext -layout` text.
4. The caption below was corrected, the stamp retaken and the candidate built by
   `make paper-rc`. The candidate differs from the build of step 3 on page 22 only; page 22
   was drawn and read again on the candidate PDF.
5. `scripts/paper_read_coverage.py --measure` measured the candidate PDF;
   `docs/PAPER-READ-COVERAGE.md` prints the outcomes.

What it was not: a person's read, a second reader, or a check of a number against its result
file. Pages 1 to 5 were not read again.

### Found and corrected

| # | Page | Was | Now | Why |
|---|---|---|---|---|
| M1 | 11 | worker intervals: "in as few as … under a heavy-tailed model with the same design effect" | "… with the design effect set to the threshold" | The value is the lowest over every population of `data/deff_jackknife_coverage_posthoc.json`; the one that gives it has the design effect at the registered threshold, not the observed one (the tenth-wave verifier's N2). |
| M2 | 11 | factory intervals: "in as few as … under the heavy-tailed model" | "under a heavy-tailed model with the observed design effect" | After M1 "the heavy-tailed model" would point at the wrong population; the factory minimum is the observed-design-effect one. |
| M3 | 22 | Table 17 caption: the Kish factor "is nearly twice" the mean cluster size "at both levels" | "is about twice" | The table's factory rows print more than twice. |

`tests/test_paper_eye_read_wording.py` holds M1 and M2 to the population that gives each
level's minimum in the result file, and M3 to the rows of `paper/generated/cluster_detail.tex`.
No number, macro or generated file changed.

### The earlier lists, on this candidate

Still there, by the reader: L1 and L17 (page 6; "below the level" now stands three times in
the paragraph), L2 (page 7), L5 (pages 9 and 12), L18 (page 11), L13 (page 12), L14 (page 13),
L10 and L25 (page 18), L23 (page 20), L24 (pages 15 and 21), L7, L22 and L26 (page 22), L8
(page 23), L9 (page 24). L3, L4, L6, L12, L15, L20 and L28 are measured in
`docs/PAPER-READ-COVERAGE.md`; what moved: Figure 4 and Table 7 are now on page 13 under the
heading of the next section, a page after the sentence that cites them, and the Model 1 bullet
is no longer split (L12); Table 8 is at the top of page 14, a page after its section begins
(L20); pages 7 and 12 end short because the floats after them did not fit.

### Found and left, new

| # | Page | Where | What | Why left |
|---|---|---|---|---|
| L29 | 15, 16 | Limitations | The section opens "Every limitation of this audit is collected here once" and has no item for what D181 and D182 added: the dependence tests are one-sided with no side registered, the comparison of gold with unlabelled frames is weak reassurance, the jackknife intervals do not hold their level. Each is said where its result is. | Adding an item is the author's, and lengthens a page. |
| L30 | 19 | Table 11, last row | The row of what was added outside the registration names neither the comparison of gold with unlabelled frames nor the simulated coverage of the jackknife intervals. Both are called post hoc where they are reported. | As K4 was a disclosure added, this could be; it changes a typed table and was left to the author with L29. |
| L31 | 17 | Conclusion | The conclusion stands alone on a page that is mostly empty, and the paper is a page longer for it. | A layout pass with its own read, as L6. |

### What stays to retake

The record is current while nothing under `paper/` other than
`paper/generated/provenance.tex`, and none of `MEASUREMENT_CARD.json`, `CITATION.cff` and
`.zenodo.json`, changes. Cases A and B of the second read apply with `7605de7` in place of
`2995d29`. The section below is unchanged: no person has read any page.

## The additions after the fifth read (D200): what L29 and L30 named, on no candidate

Made on `hillclimb/w12/vernier-paper-limitations-deviation-disclosure`, cut from the eleventh
integrated head, for the eleventh-wave verifier's N3. The table above is a dated record and is
not edited; L29 and L30 stay listed there and in `docs/PAPER-READ-LEDGER.json`, which is of the
candidate `7605de7`. Each addition has a test in `tests/test_paper_limitations_disclosure.py`.
No number was typed, and no macro or generated file changed: every figure in the added text is
a macro the reporting section already prints.

| # | Where | Was | Now |
|---|---|---|---|
| K6 (L29) | Limitations | No item for what D181, D182 and D192 added. | Three items: the comparison of gold with unlabelled frames is weak, with the differences it could have separated and the pooled tests; the jackknife intervals on the design effects do not hold their level, miss on one side, and leave the registered verdict on H2 as it is; the tests of shared judge error are one-sided, with no side or family registered. |
| K7 (L30) | Table 11, last row | Named neither the comparison of gold with unlabelled frames nor the simulated coverage of the jackknife intervals. | Names both, and the two-sided readings of the dependence tests and the families their correction is taken over, each with the section that reports it. |

L31 is left: the conclusion's page is a layout matter and no layout was changed.

**What was looked at, and what was not.** The work tree's `paper/` was copied outside the
tracked tree and compiled once with the command `make paper` uses. The log reports no overfull
box, the PDF has as many pages as the candidate record's, the three items sit on the pages
L29 names and the row on the page L30 names, and the table and its caption end on that page.
The extracted text of those pages was read by the program that wrote the items. No page was
drawn and read as printed, no page text digest was taken, and nothing was added to the ledger:
**this is not a read, by a program or by a person.** The scratch PDF is not committed and its
footer carries the stale stamp.

**No candidate record is of this text.** `docs/PAPER-RC.{json,md}` were stale before this
change (D194) and are more so after it: the Limitations and Table 11 now differ from every
build a read has covered. `docs/PAPER-READ-COVERAGE.{json,md}` were not regenerated. The next
candidate record needs a read of the pages these additions touch, and the ledger's L29 and L30
are then for that read to close or keep.

## Sixth read (D195): the eleven pages of the merged paper that had no read

**Integration note (D201).** This section is the record of a read made on
`hillclimb/w12/vernier-paper-rc-merged-paper-infrastructure`, of that branch's paper. The
twelfth integration does not carry that branch's two corrections M4 and M5: the Limitations
items and the deviations row in the tree are D200's (the section above), which name the same
three concessions at greater length. The pages this read covers are therefore pages of a paper
that is not the one in the tree wherever D200's text moved a page; `docs/PAPER-READ-DEBT.md`,
measured at the integration's build, says which pages those are. `tests/test_paper_eye_read_wording.py`
does not hold M4 or M5; `tests/test_paper_limitations_disclosure.py` holds D200's wording.

The eleventh integration merged D191's and D192's sentences into sections 4 and 5 and left the
record of `7605de7` stale, since no read covered the merged pages (the eleventh-wave
verifier's N1). This read is of the paper in the tree and not of a candidate: no candidate
record was built, and `docs/PAPER-RC.*` still describe `7605de7`. Page numbers are those of
the build at `2dfa23a`; its PDF's SHA-256 is in `docs/PAPER-READ-DEBT.md` and in the ledger.

### What was read, and how

1. The two corrections of "Found and corrected" below were made (content commit `961c764`),
   the stamp retaken (`2dfa23a`) and the paper built (`make paper-source`).
2. `make paper-read-debt MEASURE=1` compared each page's text digest with the ledger's reads.
   Pages 1 to 8, 18, 20 to 23, 25 and 26 print, under the same page number, words D183, D184
   or D193 read. Pages 9 to 17, 19 and 24 did not: 9 to 11 hold the merged sentences, 12 to 17
   follow moved page breaks and hold the new Limitations item, 19 holds the deviations table,
   and 24 the table of committed files, in which one digest moved, above the first references.
3. Those eleven pages were drawn at 110 dpi (`make paper-read-debt DRAW=scratch/...`) and each
   was looked at alone at full size and read as printed.
4. The ledger's read block was printed by `scripts/paper_read_debt.py --read-block`, with the
   digests of the measurement, and added with L32.

What it was not: a person's read, a second reader, a read of the fifteen pages that were not
drawn again, a candidate record, or a check of a number against its result file.

### Found and corrected

Before the read, from D193's list; nothing was corrected after it.

| # | Page | Was | Now | Why |
|---|---|---|---|---|
| M4 | 16 | Limitations: no item for what sections 4 to 6 concede of three post hoc checks (L29) | an item, "Three post hoc checks are weaker than a pass may read", that repeats the three concessions and types no number | The section says every limitation is collected in it (the eleventh-wave verifier's N3). |
| M5 | 19 | Table 11, last row: named neither the comparison of gold with unlabelled frames nor the simulated coverage of the jackknife intervals (L30) | names both | Both are post hoc additions reported in sections 5 and 6. |

`tests/test_paper_eye_read_wording.py` holds each clause of M4 to the sentence of the section
it points at and M5 to both names. No number, macro or generated file other than the build
stamp changed. Both had been left to the author; the author can strike them.

### The earlier lists, on the pages read

Still there, by the reader: L18 (page 11), L5 and L13 (page 12), L14 (page 13), L24 (page 15),
L31 (page 17, the conclusion on a page mostly empty), L9 (page 24). Page 19 now ends about two
thirds down under Table 11 (as L6). Page 24's six reference notes name the pages that cite
them, and the account's machine check says the same of all of them.

### Found and left, new

| # | Page | Where | What | Why left |
|---|---|---|---|---|
| L32 | 14, 15 | Limitations | The heading and its one opening line stand at the foot of page 14; the list they introduce begins on page 15. | A layout pass with its own read, as L6 and L31. |

### What stays to retake

`docs/PAPER-RC.*` and `docs/PAPER-READ-COVERAGE.*` are of `7605de7` and are the integration's
to rebuild at its head (`make paper-rc READ=Dnnn`, then `make paper-read-coverage PDF=`). If
no other edit under `paper/` is merged, every page of that build carries a digest some
program's read recorded. If one is, `make paper-read-debt` (offline) says the account is of an
earlier paper, and `make paper-source` with `make paper-read-debt MEASURE=1` names the pages
to read again. The section below is unchanged: no person has read any page.

## Seventh read (D202): the nineteen pages of the twelfth integration's paper that had no read

The twelfth integration kept D200's Limitations items and deviations row and not the sixth
read's M4 and M5, so the pages the sixth read covers are not this tree's from page 9 on.
`docs/PAPER-READ-DEBT.md`, measured on the build at `617f0d5`, named pages 9 to 27 as holding
words no read held under that page number. This read is of the paper in the tree and not of a
candidate: no candidate record was built, and `docs/PAPER-RC.*` still describe `7605de7`.
Page numbers are those of the build at `617f0d5`; its PDF's SHA-256 is in the ledger.

### What was read, and how

1. `make paper-source` at `617f0d5`, then `make paper-read-debt MEASURE=1`. Nothing under
   `paper/` was edited before or after the read.
2. Pages 9 to 27 were drawn at 110 dpi (`make paper-read-debt DRAW=...`, into a directory git
   tracks nothing in) and each was looked at alone at full size and read as printed.
3. Where a page prints a table that another page quotes or that repeats another table, the
   reader compared the printed cells: Table 8's differences with its two rate columns; Table 12's
   pooled counts with its per-corpus and per-batch rows and with Table 14's manipulation and
   hand-count cells; the coverage sentences on page 10 with Table 13; Table 13's printed
   intervals with Tables 5 and 15; Table 16's shares with its caption; Table 17 with Table 6 and
   the sentence on page 11; the page column of Table 18 with the page each caption is on; the
   "read by" column of Table 19 with the rows of Table 18; the appendix index with the page
   each appendix starts on; the conclusion's counts of labels with Tables 5 and 7. All agree.
   This is a comparison of printed cells with printed cells, not with a result file.
4. The ledger's read block was printed by `scripts/paper_read_debt.py --read-block`, with the
   digests of the measurement, and added with L33 and L34.

What it was not: a person's read, a second reader, a read of pages 1 to 8 (which count through
D183, D184 and D193), a candidate record, or a check of a number against its result file.

### Found and corrected

Nothing. No file under `paper/` changed.

### The earlier lists, on the pages read

Still there, by the reader: L5 (page 9, Figure 2), L18 (page 11), L13 (page 12), L14 (page 13),
L24 (pages 15 and 22), L10 and L25 (page 19), L23 (page 21), L7 and L22 (page 23), L8 (page 24),
L9 (page 25, where Table 19 now is). L12 as it now falls: it is the Model 2 bullet that begins
on page 12 and resumes on page 13 below Figure 4 and Table 7. Pages 19, 20 and 21 end well
short of full (as L6). Not there on this build, by the reader: L20 (Table 8 heads page 14,
after the heading on page 13 and the sentence that introduces it) and L32 (the Limitations
heading opens page 15 with its list under it). L31 reads differently: the conclusion begins
low on page 17 and its last two lines run onto page 18 (L33 below). The ledger's rows for
these are not edited; `docs/PAPER-READ-COVERAGE.md` decides the ones a program can, on the
candidate record's PDF, when that record is rebuilt.

### Found and left, new

| # | Page | Where | What | Why left |
|---|---|---|---|---|
| L33 | 18 | Conclusion | The last two lines of the conclusion stand alone on page 18; the rest of the page is empty and the paper is a page longer for them. | A layout pass with its own read, as L6 and L31. |
| L34 | 14 | Table 8 | The column "diff (pp)" prints every difference without a sign. The open judge is below the published figure in four rows and above it in the two marked rows; the caption does not say the column is a magnitude. | Generated by `scripts/export_paper_tables.py`; signed or labelled absolute is the author's choice, and the text beside the table gives the direction. |

### What stays to retake

`docs/PAPER-RC.*` and `docs/PAPER-READ-COVERAGE.*` are of `7605de7` and are the integration's
to rebuild at its head (`make paper-rc READ=Dnnn`, then `make paper-read-coverage PDF=`).
`docs/PAPER-RC-RECONCILE.md` (`make paper-rc-reconcile`, offline) says, from the committed
records, which pages a rebuilt record would hold with a program's read behind them and which
it would not. If another edit under `paper/` is merged, `make paper-read-debt` (offline) says
the account is of an earlier paper, and `make paper-source` with
`make paper-read-debt MEASURE=1` names the pages to read again. The section below is
unchanged: no person has read any page.

## A read by a person

None is recorded. When an author reads the candidate, `docs/PAPER-PERSON-READ-OWNER-PACKET.md`
(`make paper-person-read-owner-packet`, D223) is the executable packet: it names the PDF and
each page's digest, states the attestation schema, and holds the rollback controls. In short:

1. Read the PDF whose SHA-256 is `pdf.sha256` in `docs/PAPER-RC.json`, at reading size and as
   printed. The packet's first table is the page accounting for that read; a program's read of
   the same words is not credit toward it.
2. Write a decision entry, in the first person or naming the reader, that contains the
   reader's name, that SHA-256 in full, the pages read and what was found.
3. Write the prospective attestation outside the tracked tree with exactly the keys `name`,
   `date`, `pdf_sha256`, `pages`, `decision_entry` and `statement`, then run
   `python3 scripts/paper_person_read_owner_packet.py --format-attestation <file>`. It prints
   the attestation element and the matching `reads` element, with the page text digests of the
   pages read (from `docs/PAPER-RC.json`, `inspection.pages[].text_sha256`), or refuses. It
   writes neither.
4. Only if it validates, add both printed elements to `docs/PAPER-READ-LEDGER.json`; then
   `make paper-read-accounts`, `make paper-person-read-owner-packet`, commit.

`make check-paper-read-coverage` refuses a person's read without that attestation, an
attestation whose entry does not hold the name and the SHA-256, and one whose shape, pages or
matching read fail the schema. It cannot tell who typed the entry or whether the read happened;
the commit's author and the repository's history are what stand behind it. No agent working on
this repository adds one.
