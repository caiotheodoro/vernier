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

## Publishing (manual, not done by any target)

1. `make validate` and `make release` on the commit to be released, with a clean tree. That
   commit is a stamp commit: after the last content commit, run `make paper-tables` and commit
   `paper/generated/provenance.tex` alone. `make paper` may be run before `make release`.
2. GitHub: create the release for the tag and attach the three bundles, `RELEASE_INDEX.json`
   and `SHA256SUMS`.
3. Hugging Face: extract the dataset and model bundles and push their contents to the
   respective repositories. `MANIFEST.sha256` may be pushed with them.
4. Run the check in `AGENTS.md` rule 5 on what was published.
