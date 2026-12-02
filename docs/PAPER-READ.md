# The paper read by eye: defect list and rebuild runbook

What a read of every page of the paper found, what was corrected, what was left, and the exact
steps that rebuild `docs/PAPER-RC.{json,md}` on a later head. Decision entry: D162 in
`docs/DECISIONS.md`. The seventh-wave verifier's nonblocking items 2 (the release candidate
record described the paper before D158) and 4 (the paper line "an independent open-weights
judge") are what this answers.

No number in this file is a result. Page numbers are PDF pages of the candidate
`docs/PAPER-RC.md` records; line numbers are of `paper/vernier.tex` at that candidate.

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
