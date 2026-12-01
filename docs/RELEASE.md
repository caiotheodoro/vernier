# Release packaging

`make release` builds the public bundles and the checksums that identify them. It uploads
nothing: `scripts/build_release.py` contains no network code, and the index it writes says
`"uploaded": false`. Publishing is the manual step at the end of this file.

## What is built

`release/dist/` (gitignored, derived) holds:

| File | Contents | Intended destination |
|---|---|---|
| `vernier-source-<version>-<commit>.tar.gz` | every git-tracked file at the commit | GitHub release asset |
| `vernier-hf-dataset-<version>-<commit>.tar.gz` | the output of `scripts/export_hf_dataset.py` | Hugging Face dataset repository |
| `vernier-hf-model-<version>-<commit>.tar.gz` | the output of `scripts/export_hf_model.py` | Hugging Face model repository |
| `RELEASE_INDEX.json` | every bundle and every file in it, with sizes and SHA-256s; the source commit; the frozen-input digests | attach beside the bundles |
| `SHA256SUMS` | `sha256sum -c` lines for the bundles and the index | attach beside the bundles |

Each bundle carries a `MANIFEST.sha256` at its root, so an extracted copy can be checked with
`sha256sum -c MANIFEST.sha256` and nothing else.

The index is not committed. It names the commit it was built from, so a committed copy would
be stale at the commit that added it. Rebuild it; that is the point of it being deterministic.

## What deterministic means here

Two builds of the same commit produce the same bytes. Files are added in sorted path order;
every tar member carries the commit's timestamp, uid and gid 0, no owner names, and mode 0644
or 0755; the gzip header has no filename and no timestamp; the index holds no wall-clock time
and no machine path. `tests/test_build_release.py` builds twice and compares bytes, and
separately builds a fixture repository from two different checkout locations.

One limit, stated rather than hidden: the compressed bytes also depend on the zlib that Python
links. The index therefore records two digests per bundle. `tar_sha256`, over the uncompressed
tar stream, is the canonical one and does not depend on zlib. `sha256`, over the `.tar.gz`, is
what `SHA256SUMS` checks and can differ on a machine whose zlib differs. Cross-machine and
cross-Python-version equality of `sha256` has not been measured.

The Hugging Face bundles are as deterministic as the two exporters. The model bundle copies
`data/rung1_probe.joblib` byte for byte; it does not retrain.

## What the build refuses

- Tracked files that differ from HEAD. Each file's bytes must hash to the git blob the index
  names, and the index must equal HEAD. `--allow-dirty` overrides this, marks the index
  `"dirty": true`, and suffixes every bundle name with `-dirty`.
- Through `make release` only: a commit whose `paper/generated/provenance.tex` does not name
  the content commit (`make check-paper-stamp`, `docs/DECISIONS.md` D111). The paper source in
  the bundle then prints the commit it was built from, and `make paper` before `make release`
  leaves the tree clean. `scripts/build_release.py` called directly does not run this check.
- Any path under `docs/private/` (`AGENTS.md` rule 5), and any `.env` file other than
  `.env.example`.
- Image, video or parquet bytes in either Hugging Face bundle (`docs/ETHICS.md` section 4).
  The source bundle does contain the Space's thumbnail atlas, as the git repository does.
- A file matching a credential pattern (Hugging Face, GitHub, OpenAI- and Anthropic-style
  keys, AWS access key ids, PEM private keys). This is a narrow pattern scan, not a proof of
  absence.
- A frozen input that no longer equals `release/FROZEN-INPUTS.sha256`.

## Frozen inputs

`release/FROZEN-INPUTS.sha256` locks the two pre-registrations, the rubric, every membership
manifest under `data/membership/` (the G200 gold sets among them), the rater's primary and retest labels, and the four upstream prompt
texts. `make check-frozen` is part of `make validate` and fails if any of them changes or
disappears.

What the lock does and does not show: it records the bytes of those files at the commit that
added the lock. It detects an edit after that commit. It says nothing about edits before it;
`git log -- <path>` is the record for that. `--write-frozen-lock` adds newly matching files
and refuses to re-lock a changed one, so the lock cannot be used to bless an edit without
deleting a line by hand, which shows in the diff.

## Verifying a release

With a checkout:

    python3 scripts/build_release.py --verify release/dist

It re-hashes the bundles against `SHA256SUMS` and the index, unpacks each bundle in memory,
and checks every member against both the index and the bundle's own manifest. It needs no git
history. Without a checkout:

    sha256sum -c SHA256SUMS
    tar xzf vernier-source-*.tar.gz && cd vernier-source-* && sha256sum -c MANIFEST.sha256

To check that a bundle really is a given commit, check that commit out and run `make release`;
`tar_sha256` must match.

## The paper's source archive

`make paper-source` (`scripts/build_paper_source.py`, D112) packages `paper/` on its own, apart from the release bundle: the TeX source, `refs.bib`, the compiled `vernier.bbl`, the generated tables, a `00README.txt` and a `MANIFEST.sha256`, written to `paper/dist/` (gitignored) with the PDF and a `PAPER_SOURCE.json` record. It needs `tectonic`, and uses `pdflatex` as a second engine when it is installed. It refuses a dirty `paper/`, a stale generated table or build stamp, a file the source reads that is not in the archive, and a compile with an undefined reference or a box more than five points too wide. `python3 scripts/build_paper_source.py --verify FILE` unpacks an archive, re-hashes it against its manifest and record, and recompiles it. It uploads nothing.

`make paper-rc` (`scripts/paper_release_candidate.py`, D118) builds that archive and then reads the PDF with poppler: the footer stamp and page number on every page, the page numbers the appendix index and the provenance table print, the result-file digests the paper prints, fonts and metadata. It writes `docs/PAPER-RC.json` and `docs/PAPER-RC.md`, which are committed, and stops without writing if any check fails. `make check-paper-rc` is the offline check that the record still describes the paper at HEAD. It is not in `make validate`, so a paper edit does not have to rebuild the candidate; what validate holds instead (`make check-paper-rc-status`, D139) is that `docs/HANDOFF.md` says whether the record is current or stale, which `make paper-rc-status` rewrites offline. `make paper-rc READ=Dnnn` records which decision entry holds the read of the pages by eye. None of these tags, deposits or uploads.

## Publishing (manual, not done by any target)

What is already published is observed, not remembered: `docs/AVAILABILITY.md` (`make
availability`, dated) lists the files uploaded to each tag's GitHub release, whether each is
the file Zenodo holds for that version, and how far the checkout is from the version tag.
Read it before step 2, and re-run it after step 3 (`docs/DECISIONS.md` D116). It is taken on
a committed tree and names that commit; `make validate` fails once a file it hashed has
changed (`scripts/snapshot_freshness.py`, D125), so it cannot be carried across a change to
the files it compares. After a deposit, a tag push or a Hub publish, rerunning it changes what it
observed, and `make validate` then fails at every sentence in the current-state documents
that still states the earlier observation (`scripts/snapshot_claims.py`, D136); rewriting
those sentences is part of the release step, not a follow-up.

1. `make validate` and `make release` on the commit to be released, with a clean tree. That
   commit is a stamp commit: after the last content commit, run `make paper-tables` and commit
   `paper/generated/provenance.tex` alone. `make paper` may be run before `make release`.
2. GitHub: create the release for the tag and attach the three bundles, `RELEASE_INDEX.json`
   and `SHA256SUMS`.
3. Hugging Face: `make space`, then `make hf-plan`, and read `docs/HF-PUBLISH-PLAN.md`; then
   `HF_TOKEN=... make hf-publish`. See the next section. (The dataset and model bundles hold
   the same files as the trees the plan stages, plus a `MANIFEST.sha256`.)
4. Run the check in `AGENTS.md` rule 5 on what was published.

## The Hugging Face repositories: plan first, then publish (D115)

Three Hub repositories are published from this one: the dataset, the model and the Space.
`scripts/hf_publish.py` stages all three, asks the Hub what each serves now, and writes the
difference file by file.

| Target | What it does | Network | Writes to the Hub |
|---|---|---|---|
| `make hf-plan` | stages `hf/dataset/`, `hf/model/` and reads `space/dist/` plus `space/README.md`; compares each staged file with the Hub's by content; rewrites `docs/HF-PUBLISH-PLAN.json` and its rendering | anonymous GETs | no |
| `make check-hf-publish` | in `make validate`: the rendering is generated; the staged dataset, the staged model and the committed Space data pass the correction checks; and every file the committed plan staged from tracked sources still has the bytes it recorded (D125) | none | no |
| `make hf-package` | `make hf-plan`, and also writes the staged bytes, the plan and `SHA256SUMS` to `hf/package/` (gitignored) (D124) | anonymous GETs | no |
| `make hf-package-verify` | re-hashes `hf/package/` against its plan and re-runs the correction checks on its bytes (D124) | none | no |
| `make hf-package-offline` | after `make space`: stages the three trees from the checkout, refuses unless every file has the bytes the committed plan names, and writes them with that plan to `hf/package/`; observes nothing on the Hub (D137) | none | no |
| `make check-space-build` | after `make space`: the built Space is, file for file, the bytes the committed plan names; standard library only; CI's `space` job runs it (D137) | none | no |
| `make hf-load-check` | loads every staged dataset config with `datasets` and rewrites `docs/HF-DATASET-LOAD.json`; needs an interpreter with `datasets` (`DATASETS_PYTHON=...`), which is not one of this project's extras (D124) | none | no |
| `make hf-publish-dry-run` | verifies `hf/package/`, holds it to the checkout as an upload does, and runs the upload path on it with `huggingface_hub`'s own operations and a recording stand-in for the API; prints the commits it would send (D140) | none | no |
| `make hf-load-verify` | loads every config from `hf/package/dataset/` and compares with `docs/HF-DATASET-LOAD.json`, versions aside; writes nothing; needs `DATASETS_PYTHON` as above (D140) | none | no |
| `make hf-ready` | one command: `make space`, `check-space-build`, `hf-package-offline`, `hf-package-verify`, `hf-publish-dry-run`, and `hf-load-verify` where `datasets` is available (it says so when it is not) (D140) | none | no |
| `make hf-publish-package` | `make hf-ready`, then uploads exactly `hf/package/` after observing the Hub again; with no token it stops before building anything (D140) | yes | yes, with `HF_TOKEN` |
| `make hf-publish` | builds the plan again and applies it: one commit per repository holding the plan's adds, updates and deletes, then compares again and rewrites the plan | yes | yes, with `HF_TOKEN` |

How a file is compared: the Hub's tree listing gives the git blob id of an ordinary file and
the SHA-256 of an LFS file. Both are computed from the staged bytes, so nothing is downloaded
to decide `add`, `update`, `unchanged` or `delete`. `.gitattributes` is the Hub's and is kept.

The correction checks are the reason this is a script and not three `hf upload` lines. They
refuse a staged tree in which: the manipulation calibration block carries an ECE or is not
marked as retracted (D097); the dataset card states a manipulation ECE as a number or omits
the retraction; a `results/` file is not the committed `data/` file; the card cites a result
file the release omits; the Space's `stats.json` was built from another card; `space/dist/`
holds data older than `space/public/data/` (D099 was that mistake); or `index.html` names an
asset that is not staged. With the network, one more: the manipulation ECE the Hub serves at
that moment must not appear in any staged card or JSON.

Since D124 the dataset checks also ask whether a reader could load what would be published:
every config carries the same columns in every row and one type per column; a column that is
null in its first row and filled later is declared under `dataset_info` in the card, because
the Hub otherwise infers the null type and the config does not load (the `membership` config
on the Hub fails this way; the plan records the viewer's answer); `size_categories` is the
bucket the row counts fall in; and a committed `data/<name>.json` that the paper, the writeup
or the README cites by path is shipped. `docs/HF-DATASET-LOAD.json` is the record of loading
every staged config with `datasets`, with a control that removes the declaration;
`make check-hf-publish` fails when that record is about other files than the ones staged.

The plan is a dry run that can be executed as written (D124). It lists the commits an upload
would issue (repository, branch, parent revision, message, files written and deleted) and one
digest over every staged file. `make hf-package` puts those bytes in `hf/package/` with the
plan; `HF_TOKEN=... python3 scripts/hf_publish.py --upload --from-package hf/package` uploads
them and refuses a package that does not verify. A package must also be this checkout's: built
at its HEAD, or carrying the committed plan while the checkout still stages every byte that
plan names, the built Space included (D137).

The same package can be rebuilt with no network (D137). In a clone, `make space
hf-package-offline` stages the three trees and compares every file with the SHA-256 the
committed plan lists; if all agree it writes `hf/package/` with that plan unchanged, and
`make hf-package-verify` then passes. A reader can check the plan's package digest this way
without trusting the machine that planned it. What the Hub served is not re-observed: the
package's plan is as old as the committed one, and an upload from it observes the Hub again
before it sends anything.

In one command (D140): `make hf-ready` does all of the above offline and then runs the upload
path on the package without sending anything. It needs node and no credential. The commits it
prints are the plan's, with the size and SHA-256 `huggingface_hub` computed for each file.
`HF_TOKEN=... make hf-publish-package` does the same and then uploads that package. The dry
run names the Hub revisions the committed plan observed as parents; the upload observes the
Hub again first. `docs/observations/hf-dry-run/` holds the dry runs and dataset loads D140
cites.

The plan has an observed half and a derived half (D140). The derived half (staged hashes,
configs, check results, the card, lock and package digests) is recomputed from the checkout
by `make check-hf-publish` for the dataset and the model, and by `make hf-package-offline`
for all three; a plan that states a derived value the tree does not produce is refused. A
rebuilt plan prints which keys changed from the one it replaced, the date aside.

`make hf-publish` refuses without `HF_TOKEN`, on any failing check, when tracked files
differ from the commit, and when a staged file is no longer the file the plan hashed. After
the upload it compares again and fails if anything is still left to change. Each commit names the Hub revision the plan observed as its parent, so
a Hub repository that moved in between is refused by the Hub rather than overwritten.

Limits. The upload path has run only against a stand-in for the API (the tests, and since
D140 `make hf-publish-dry-run` on the real package); it
has not been run against the Hub. Whether the Hub's viewer converts `membership` once its
columns are declared is not observed until someone publishes; the local load is. The plan is one observation and is stale once either side
moves. The Space's JavaScript bundle is named by a content hash of what the build produced.
Since D137 the bundle is held too: `scripts/check_space_build.py` compares every built file
with the plan's hash, and CI's `space` job runs it on its own build, so a change to the Space
sources, to `space/package-lock.json` or to the toolchain that moves the bundle turns that job
red until the plan is retaken. `make validate` does not build the Space and does not run that
check. Which node versions have been seen to build the same bundle is in D137, not here. Old bundles left on
the Hub by earlier uploads are listed under `delete`.
