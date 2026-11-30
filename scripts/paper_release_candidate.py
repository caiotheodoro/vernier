"""Inspect the paper build at HEAD page by page and record it as a release candidate (D118).

    python3 scripts/paper_release_candidate.py           # after `make paper-source`; writes docs/PAPER-RC.{json,md}
    python3 scripts/paper_release_candidate.py --check   # offline: is the committed record still this paper's?

`scripts/build_paper_source.py` proves the source archive is closed, fresh and compiles alone.
It does not open the PDF. This does, with poppler (`pdfinfo`, `pdftotext`, `pdffonts`), and
holds what a reader of the PDF sees to what the repository says:

- every page carries the build stamp in its footer, with the commit and card digest the
  committed `paper/generated/provenance.tex` names, and its own page number;
- the stamp's commit is the content commit (D111) and its card digest is the committed card's
  `content_digest`, which is recomputed here from the card's content;
- every page number the paper prints about itself is right: the appendix index, and the page
  column of the provenance table, are compared with the page each heading or caption is on;
- every result-file size and digest printed in the paper's digest table is that file's, now;
- no unresolved reference is printed, every font is embedded, the page size is one size, and
  the PDF's title, authors and creation date are the release metadata's.

It then records what a release would consist of: the archive, the PDF, their digests, the
version and date `CITATION.cff` and `.zenodo.json` carry, how the checkout stands against the
version tag, and the bundles `make release` built at the same commit when they are on disk.

Nothing here tags, deposits, uploads or renames a version. The record names the commit it
was built at, so the commit that carries it is a later one; `--check` says whether the paper
sources at HEAD are still that commit's, the build stamp aside. No wall-clock time is
recorded: the same commit and the same engines give the same record.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_paper_source as bps  # noqa: E402
import build_release as br  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier-paper-rc/1"
RECORD = "docs/PAPER-RC.json"
RENDERED = "docs/PAPER-RC.md"
POPPLER = ("pdfinfo", "pdftotext", "pdffonts")

_STAMP_MACRO = re.compile(r"\\newcommand\{\\(vernier[A-Za-z]+)\}\{([^}]*)\}")
_SECTION = re.compile(r"\\section\{([^}]*)\}")
_DIGEST_ROW = re.compile(r"\\path\{([^}]+)\} & ([0-9{},]+) & \\texttt\{([0-9a-f]+)\} & \d+ \\\\")
_INDEX_ROW = re.compile(r"^\s*([A-Z])\s+(\d+)\s{2,}\S")
_PROV_ROW = re.compile(r"^\s*(Table|Figure) (\d+)\s+(\d+)\s+\S+\.tex\b")
_CAPTION = re.compile(r"^\s*(Table|Figure) (\d+):")
_FOOTER = re.compile(r"commit (\S+) · card (\S+)\s+(\d+)\s*$")


class CandidateError(RuntimeError):
    """The record cannot be written or does not check. The message says what and why."""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _git_ok(repo: Path, *args: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True).returncode == 0


def _run(*cmd: str) -> str:
    return subprocess.run(list(cmd), check=True, capture_output=True, text=True).stdout


def _plain(text: str) -> str:
    """PDF text with ligatures and typographic marks folded, as the TeX source spells them."""
    return unicodedata.normalize("NFKD", text).replace("’", "'")


def _detex(title: str) -> str:
    return re.sub(r"\s+", " ", title.replace("\\texttt", "").replace("{", "").replace("}", "")).strip()


# ── what the PDF shows ──────────────────────────────────────────────────────────────────────


def pdf_pages(pdf: Path) -> list[str]:
    text = _run("pdftotext", "-layout", str(pdf), "-")
    pages = text.split("\f")
    return [_plain(p) for p in (pages[:-1] if pages and not pages[-1].strip() else pages)]


def pdf_info(pdf: Path) -> dict[str, str]:
    """`pdfinfo` over every page, so each page's size is a key of its own."""
    out = _run("pdfinfo", "-isodates", "-f", "1", "-l", "99999", str(pdf))
    return {
        re.sub(r"\s+", " ", k.strip()): v.strip()
        for k, v in (line.split(":", 1) for line in out.splitlines() if ":" in line)
    }


def pdf_fonts(pdf: Path) -> list[dict[str, str]]:
    lines = _run("pdffonts", str(pdf)).splitlines()[2:]
    fonts = []
    for line in lines:
        m = re.match(r"^(\S+)\s+(.*?)\s{2,}\S+\s+(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
        if not m:
            raise CandidateError(f"pdffonts line not understood: {line!r}")
        fonts.append({"name": m.group(1), "type": m.group(2).strip(), "embedded": m.group(3)})
    return fonts


def stamp_macros(repo: Path) -> dict[str, str]:
    return dict(_STAMP_MACRO.findall((repo / "paper" / bps.STAMP).read_text()))


def appendix_titles(tex: str) -> dict[str, str]:
    """Appendix letter -> heading text, from the `\\section`s after `\\appendix`."""
    tail = bps._strip_comments(tex).split("\\appendix", 1)
    titles = _SECTION.findall(tail[1]) if len(tail) == 2 else []
    return {chr(ord("A") + i): _detex(t) for i, t in enumerate(titles)}


def inspect_pages(pages: list[str], *, rev: str, digest: str, appendices: dict[str, str]) -> dict[str, Any]:
    """Per-page facts and the list of things that are wrong. Pure: takes page texts."""
    problems: list[str] = []
    rows: list[dict[str, Any]] = []
    captions: dict[str, int] = {}
    heading_page: dict[str, int] = {}
    index_rows: dict[str, int] = {}
    prov_rows: dict[str, int] = {}
    for n, text in enumerate(pages, start=1):
        lines = [ln for ln in text.splitlines() if ln.strip()]
        footer = _FOOTER.search(lines[-1]) if lines else None
        if not footer:
            problems.append(f"page {n}: no build stamp in the footer")
        else:
            if footer.group(1) != rev:
                problems.append(f"page {n}: footer names commit {footer.group(1)}, the stamp file {rev}")
            if footer.group(2) != digest:
                problems.append(f"page {n}: footer names card {footer.group(2)}, the stamp file {digest}")
            if int(footer.group(3)) != n:
                problems.append(f"page {n}: prints page number {footer.group(3)}")
        if "??" in text:
            problems.append(f"page {n}: prints an unresolved reference (??)")
        in_index = "Appendix index" in text
        for line in lines:
            cap = _CAPTION.match(line)
            if cap:
                captions.setdefault(f"{cap.group(1)} {cap.group(2)}", n)
            prov = _PROV_ROW.match(line)
            if prov:
                prov_rows[f"{prov.group(1)} {prov.group(2)}"] = int(prov.group(3))
            idx = _INDEX_ROW.match(line) if in_index else None
            if idx and idx.group(1) in appendices:
                index_rows.setdefault(idx.group(1), int(idx.group(2)))
            for letter, title in appendices.items():
                if letter not in heading_page and re.match(rf"^\s*{letter}\s{{2,}}{re.escape(title)}\s*$", line):
                    heading_page[letter] = n
        rows.append(
            {
                "page": n,
                "stamped": bool(footer),
                # the right-hand running header: the section the page is filed under
                "header": re.sub(r"\s{2,}", " ", re.split(r"\s{3,}", lines[0].strip())[-1]) if n > 1 and lines else "",
                "characters": sum(len(ln.strip()) for ln in lines),
                "captions": sorted(
                    (k for k, v in captions.items() if v == n),
                    key=lambda k: (k.split()[0], int(k.split()[1])),
                ),
            }
        )
    for letter, title in appendices.items():
        if letter not in heading_page:
            problems.append(f"appendix {letter} ({title}): heading not found on any page")
        elif letter not in index_rows:
            problems.append(f"appendix {letter}: no row in the appendix index")
        elif index_rows[letter] != heading_page[letter]:
            problems.append(
                f"appendix {letter}: the index says page {index_rows[letter]}, the heading is on "
                f"page {heading_page[letter]}"
            )
    if not prov_rows:
        problems.append("the provenance table's page column was not found")
    for item, page in sorted(prov_rows.items()):
        if item not in captions:
            problems.append(f"{item}: listed in the provenance table, caption not found")
        elif captions[item] != page:
            problems.append(f"{item}: the provenance table says page {page}, the caption is on page {captions[item]}")
    return {
        "pages": rows,
        "problems": problems,
        "appendix_index": {k: {"printed": index_rows.get(k), "heading_on": heading_page.get(k)} for k in appendices},
        "provenance_pages_checked": len(prov_rows),
        "captions": len(captions),
    }


def check_printed_digests(repo: Path) -> tuple[int, list[str]]:
    """Every size and digest in the paper's digest table against the file in the checkout."""
    table = (repo / "paper" / "generated" / "source_digests.tex").read_text()
    rows = _DIGEST_ROW.findall(table)
    problems = []
    for path, size, digest in rows:
        data = (repo / path).read_bytes()
        if len(data) != int(re.sub(r"[{},]", "", size)):
            problems.append(f"{path}: the paper prints {size} bytes, the file has {len(data)}")
        if not hashlib.sha256(data).hexdigest().startswith(digest):
            problems.append(f"{path}: the paper prints digest {digest}, the file's begins {hashlib.sha256(data).hexdigest()[:16]}")
    if not rows:
        problems.append("paper/generated/source_digests.tex: no row understood")
    return len(rows), problems


def check_card_digest(repo: Path, printed: str) -> list[str]:
    from vernier.card import compute_digest
    from vernier.models import MeasurementCard

    card = MeasurementCard.model_validate_json((repo / "MEASUREMENT_CARD.json").read_text())
    problems = []
    if compute_digest(card) != card.content_digest:
        problems.append("MEASUREMENT_CARD.json: content_digest is not the digest of its content")
    if not card.content_digest.removeprefix("sha256:").startswith(printed):
        problems.append(f"the stamp's card digest {printed} is not the committed card's")
    return problems


# ── what a release would consist of ─────────────────────────────────────────────────────────


def release_metadata(repo: Path) -> dict[str, Any]:
    cff = (repo / "CITATION.cff").read_text()
    zen = json.loads((repo / ".zenodo.json").read_text())

    def scalar(key: str) -> str | None:
        m = re.search(rf'^{key}:\s*"?([^"\n]+?)"?\s*$', cff, re.M)
        return m.group(1) if m else None

    version = scalar("version")
    authors = [
        f"{given} {family}"
        for family, given in re.findall(
            r'family-names:\s*"?([^"\n]+?)"?\s*\n\s*given-names:\s*"?([^"\n]+?)"?\s*\n', cff
        )
    ]
    out: dict[str, Any] = {
        "citation_cff": {
            "version": version, "date_released": scalar("date-released"), "doi": scalar("doi"),
            "title": scalar("title"), "authors": authors,
        },
        "zenodo_json": {"version": zen.get("version"), "publication_date": zen.get("publication_date")},
    }
    tag = f"refs/tags/{version}"
    if version and _git_ok(repo, "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}"):
        tag_commit = _git(repo, "rev-parse", f"{tag}^{{commit}}")
        shallow = _git(repo, "rev-parse", "--is-shallow-repository") == "true"
        out["version_tag"] = {
            "name": version,
            "commit": tag_commit,
            "is_ancestor_of_candidate": _git_ok(repo, "merge-base", "--is-ancestor", tag_commit, "HEAD"),
            "commits_candidate_is_ahead": None if shallow else int(_git(repo, "rev-list", "--count", f"{tag_commit}..HEAD")),
            "paper_files_differing_from_tag": _git(repo, "diff", "--name-only", tag_commit, "HEAD", "--", "paper").splitlines(),
        }
    else:
        out["version_tag"] = None
    gate = subprocess.run(
        [sys.executable, str(repo / "scripts" / "check_release_metadata.py")], capture_output=True, text=True
    )
    out["check_release_metadata"] = "pass" if gate.returncode == 0 else "fail"
    return out


def release_bundles(repo: Path, commit: str) -> dict[str, Any] | None:
    """The bundles `make release` left under release/dist/, if they are this commit's."""
    index_path = repo / "release" / "dist" / "RELEASE_INDEX.json"
    if not index_path.exists():
        return None
    index = json.loads(index_path.read_text())
    if index.get("source_commit") != commit or index.get("dirty"):
        return None
    return {
        "index_sha256": br._sha256(index_path.read_bytes()),
        "uploaded": index.get("uploaded"),
        "artifacts": [
            {k: a[k] for k in ("filename", "bytes", "sha256", "tar_sha256", "n_files")}
            for a in index["artifacts"]
        ],
    }


# ── the record ──────────────────────────────────────────────────────────────────────────────


def build(repo: Path, dist: Path) -> dict[str, Any]:
    missing = [t for t in POPPLER if not shutil.which(t)]
    if missing:
        raise CandidateError(f"poppler is needed to read the PDF; not on PATH: {', '.join(missing)}")
    if _git(repo, "status", "--porcelain", "--untracked-files=no"):
        raise CandidateError("tracked files differ from HEAD; a candidate is a commit")
    record_path = dist / bps.RECORD_NAME
    if not record_path.exists():
        raise CandidateError(f"{record_path} does not exist; run `make paper-source` first")
    source = json.loads(record_path.read_text())
    commit = _git(repo, "rev-parse", "HEAD")
    if source["commit"] != commit or source["dirty"] or not source["stamp"]["checked"]:
        raise CandidateError(
            f"{record_path} was built at {source['commit'][:12]}"
            f"{' from a dirty tree' if source['dirty'] else ''}, HEAD is {commit[:12]}; run `make paper-source`"
        )
    import export_paper_tables as ept

    stamp = stamp_macros(repo)
    rev, digest = stamp["vernierGitRev"], stamp["vernierCardDigest"]
    problems: list[str] = []
    if ept.content_revision(repo) != rev:
        problems.append(f"the stamp names {rev}, the content commit is {ept.content_revision(repo)}")
    archive = dist / source["archive"]["file"]
    pdf = dist / (source["archive"]["prefix"] + ".pdf")
    bps.verify(archive, compile_=False)
    if br._sha256(archive.read_bytes()) != source["archive"]["sha256"]:
        problems.append(f"{archive.name}: not the bytes the build recorded")
    if br._sha256(pdf.read_bytes()) != source["pdf"]["sha256"]:
        problems.append(f"{pdf.name}: not the bytes the build recorded")

    tex = (repo / "paper" / f"{bps.MAIN}.tex").read_text()
    pages = pdf_pages(pdf)
    inspected = inspect_pages(pages, rev=rev, digest=digest, appendices=appendix_titles(tex))
    problems += inspected["problems"]
    if len(pages) != source["pdf"]["pages"]:
        problems.append(f"the PDF has {len(pages)} pages, the compile log shipped {source['pdf']['pages']}")
    info = pdf_info(pdf)
    meta = release_metadata(repo)
    if info.get("Title") != meta["citation_cff"]["title"]:
        problems.append("the PDF title is not CITATION.cff's")
    if info.get("Author") != ", ".join(meta["citation_cff"]["authors"]):
        problems.append("the PDF author list is not CITATION.cff's")
    released = meta["citation_cff"]["date_released"]
    if not info.get("CreationDate", "").startswith(str(released)):
        problems.append(f"the PDF creation date {info.get('CreationDate')} is not the release date {released}")
    if meta["check_release_metadata"] != "pass":
        problems.append("scripts/check_release_metadata.py fails at this commit")
    fonts = pdf_fonts(pdf)
    problems += [f"font {f['name']} is not embedded" for f in fonts if f["embedded"] != "yes"]
    problems += [f"font {f['name']} is a bitmap (Type 3) font" for f in fonts if f["type"].startswith("Type 3")]
    sizes = sorted({v for k, v in info.items() if re.fullmatch(r"Page \d+ size", k)})
    if len(sizes) != 1:
        problems.append(f"page sizes differ: {sizes}")
    n_digests, digest_problems = check_printed_digests(repo)
    problems += digest_problems + check_card_digest(repo, digest)
    if isinstance(source["pdflatex_from_bbl"], dict) and source["pdflatex_from_bbl"]["pages"] != len(pages):
        problems.append("pdflatex and tectonic disagree on the page count")
    if problems:
        raise CandidateError("the build is not a candidate:\n  " + "\n  ".join(problems))

    return {
        "schema": SCHEMA,
        "candidate": {
            "commit": commit,
            "commit_date": _git(repo, "show", "-s", "--format=%cI", "HEAD"),
            "stamp_commit": source["stamp"]["commit"],
            "stamp_printed": rev,
            "card_digest_printed": digest,
            "claims": int(stamp["vernierNClaims"]),
            "card_verdict": stamp["vernierVerdict"].replace("\\_", "_"),
        },
        "archive": source["archive"],
        "archive_files": len(source["files"]),
        "pdf": {
            **source["pdf"],
            "file": pdf.name,
            "title": info.get("Title"),
            "authors": info.get("Author"),
            "creation_date": info.get("CreationDate"),
            "page_size": sizes[0],
            "fonts": len(fonts),
            "fonts_embedded": sum(f["embedded"] == "yes" for f in fonts),
            "font_types": sorted({f["type"] for f in fonts}),
        },
        "pdflatex_from_bbl": source["pdflatex_from_bbl"],
        "inspection": {
            "pages": inspected["pages"],
            "pages_stamped": sum(r["stamped"] for r in inspected["pages"]),
            "appendix_index": inspected["appendix_index"],
            "provenance_page_entries_checked": inspected["provenance_pages_checked"],
            "captions_found": inspected["captions"],
            "result_file_digests_checked": n_digests,
            "problems": [],
        },
        "release_metadata": meta,
        "release_bundles": release_bundles(repo, commit),
        "actions_taken": {"tagged": False, "deposited": False, "uploaded": False, "version_renamed": False},
    }


def render(rec: dict[str, Any]) -> str:
    c, a, p, meta = rec["candidate"], rec["archive"], rec["pdf"], rec["release_metadata"]
    second = rec["pdflatex_from_bbl"]
    tag = meta["version_tag"]
    out = [
        "# Paper release candidate",
        "",
        "<!-- GENERATED by scripts/paper_release_candidate.py from docs/PAPER-RC.json. Do not edit:",
        "     tests/test_paper_release_candidate.py fails if this file is not the rendering of that one. -->",
        "",
        f"The paper as built at commit `{c['commit'][:12]}` ({c['commit_date']}), read page by page by",
        "`scripts/paper_release_candidate.py`. It is a candidate: nothing was tagged, deposited or",
        "uploaded, and the version was not renamed. The commit that carries this file is a later",
        "one; `make check-paper-rc` says whether the paper sources at HEAD are still this commit's.",
        "",
        "## What was built",
        "",
        "| | |",
        "|---|---|",
        f"| Commit built | `{c['commit']}` |",
        f"| Commit the page footer prints | `{c['stamp_printed']}` (`{c['stamp_commit']}`), the content commit |",
        f"| Card digest the page footer prints | `{c['card_digest_printed']}`, the committed card's `content_digest` ({c['claims']} claims, verdict `{c['card_verdict']}`) |",
        f"| Source archive | `{a['file']}`, {a['bytes']} bytes, {rec['archive_files']} files |",
        f"| Archive SHA-256 | `{a['sha256']}` |",
        f"| Archive tar stream SHA-256 | `{a['tar_sha256']}` |",
        f"| PDF | `{p['file']}`, {p['bytes']} bytes, {p['pages']} pages, {p['page_size']} |",
        f"| PDF SHA-256 | `{p['sha256']}` |",
        f"| Engine | {p['engine']}, `SOURCE_DATE_EPOCH={p['source_date_epoch']}` |",
        f"| PDF creation date | {p['creation_date']} |",
        f"| Fonts | {p['fonts_embedded']} of {p['fonts']} embedded; {', '.join(p['font_types'])} |",
        "| Second engine, from the shipped `.bbl` | "
        + (f"{second['engine']}: {second['pages']} pages" if isinstance(second, dict) else second)
        + " |",
        "",
        "The archive's tar stream digest depends only on the commit. The gzip bytes also depend on",
        "the zlib build, and the PDF bytes on the engine and its bundle (`docs/RELEASE.md`).",
        "",
        "## What was checked on the pages",
        "",
        f"- {rec['inspection']['pages_stamped']} of {p['pages']} pages carry the build stamp in the footer, with the commit and",
        "  card digest above and their own page number.",
        "- No page prints an unresolved reference.",
        f"- The appendix index names the page each of its {len(rec['inspection']['appendix_index'])} appendices starts on.",
        f"- {rec['inspection']['provenance_page_entries_checked']} page entries in the provenance table equal the page the caption is on.",
        f"- {rec['inspection']['result_file_digests_checked']} result-file sizes and digests printed in the paper equal the committed files'.",
        "- The PDF's title and author list are `CITATION.cff`'s, and its creation date is the release date.",
        "",
        "These are the checks a program can make. Whether a page reads well is not one of them;",
        "`docs/DECISIONS.md` D118 records what a read of every page found.",
        "",
        "| Page | Running header | Tables and figures captioned | Characters |",
        "|---|---|---|---|",
    ]
    for row in rec["inspection"]["pages"]:
        out.append(
            f"| {row['page']} | {row['header'] or '(title page)'} | {', '.join(row['captions']) or '-'} | {row['characters']} |"
        )
    out += [
        "",
        "## Release metadata as it stands",
        "",
        "| | |",
        "|---|---|",
        f"| `CITATION.cff` version, date | `{meta['citation_cff']['version']}`, {meta['citation_cff']['date_released']} |",
        f"| `.zenodo.json` version, date | `{meta['zenodo_json']['version']}`, {meta['zenodo_json']['publication_date']} |",
        f"| DOI `CITATION.cff` carries | `{meta['citation_cff']['doi']}` (an earlier version's; `docs/AVAILABILITY.md`) |",
        f"| `make check-release-metadata` at the candidate | {meta['check_release_metadata']} |",
    ]
    if tag:
        ahead = tag["commits_candidate_is_ahead"]
        out += [
            f"| Tag `{tag['name']}` in this clone | `{tag['commit'][:12]}` |",
            f"| Candidate contains the tag commit | {'yes' if tag['is_ancestor_of_candidate'] else 'no'} |",
            f"| Commits the candidate is ahead of the tag | {'not determinable (shallow clone)' if ahead is None else ahead} |",
            "| Files under `paper/` that differ from the tag | "
            + (", ".join(f"`{f}`" for f in tag["paper_files_differing_from_tag"]) or "none")
            + " |",
        ]
    else:
        out.append("| Version tag in this clone | not present |")
    out += [""]
    if tag and tag["paper_files_differing_from_tag"]:
        out += [
            f"The candidate carries the name `{tag['name']}` and is not the tagged document. Releasing it",
            "under that name would leave a tag and a deposit that share a version and differ in content",
            "(`docs/DECISIONS.md` D116). The choice is the owner's and is not made here.",
            "",
        ]
    bundles = rec["release_bundles"]
    out += ["## Bundles `make release` built at the same commit", ""]
    if bundles:
        out += ["| File | Bytes | Files | SHA-256 | tar stream SHA-256 |", "|---|---|---|---|---|"]
        out += [
            f"| `{b['filename']}` | {b['bytes']} | {b['n_files']} | `{b['sha256']}` | `{b['tar_sha256']}` |"
            for b in bundles["artifacts"]
        ]
        out += ["", f"`RELEASE_INDEX.json` SHA-256 `{bundles['index_sha256']}`; its `uploaded` field is `{str(bundles['uploaded']).lower()}`.", ""]
    else:
        out += ["Not on disk for this commit when the record was written; `make release` builds them.", ""]
    out += [
        "## Rebuilding it",
        "",
        "```",
        f"git checkout {c['commit']}",
        "make paper-source          # paper/dist/: the archive, the PDF, PAPER_SOURCE.json",
        "make release               # release/dist/: the bundles, RELEASE_INDEX.json, SHA256SUMS",
        "make paper-rc              # this record, rewritten from what is on disk",
        "```",
        "",
        "`make paper-rc` at that commit rewrites this file with the same content where the engines",
        "are the same. At a later commit it describes that commit instead.",
        "",
    ]
    return "\n".join(out)


def check(repo: Path) -> dict[str, Any]:
    """Offline. The rendering is the record's, the candidate is an ancestor of HEAD, and the
    paper sources at HEAD are the candidate's, the build stamp aside."""
    record_path, rendered_path = repo / RECORD, repo / RENDERED
    if not record_path.exists():
        raise CandidateError(f"{RECORD} does not exist; run `make paper-rc`")
    rec = json.loads(record_path.read_text())
    if rec.get("schema") != SCHEMA:
        raise CandidateError(f"{RECORD}: schema {rec.get('schema')!r}, expected {SCHEMA!r}")
    if not rendered_path.exists() or rendered_path.read_text() != render(rec):
        raise CandidateError(f"{RENDERED} is not the rendering of {RECORD}; run `make paper-rc`")
    commit = rec["candidate"]["commit"]
    result: dict[str, Any] = {"candidate": commit[:12], "rendering": "ok"}
    if not _git_ok(repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"):
        result["history"] = "the candidate commit is not in this clone; not compared"
        return result
    if not _git_ok(repo, "merge-base", "--is-ancestor", commit, "HEAD"):
        raise CandidateError(f"{RECORD}: candidate {commit[:12]} is not an ancestor of HEAD")
    changed = [
        f for f in _git(repo, "diff", "--name-only", commit, "HEAD", "--", "paper").splitlines()
        if f != f"paper/{bps.STAMP}"
    ]
    card_changed = bool(_git(repo, "diff", "--name-only", commit, "HEAD", "--", "MEASUREMENT_CARD.json"))
    if changed or card_changed:
        raise CandidateError(
            f"{RECORD} describes {commit[:12]}; since then "
            + ", ".join([*changed, *(["MEASUREMENT_CARD.json"] if card_changed else [])])
            + " changed. The record is of an older paper: rebuild and run `make paper-rc`."
        )
    result["paper_at_head"] = "the candidate's, the build stamp aside"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="offline; write nothing")
    parser.add_argument("--dist", type=Path, default=_ROOT / "paper" / "dist")
    args = parser.parse_args(argv)
    try:
        if args.check:
            print(json.dumps(check(_ROOT), indent=2, sort_keys=True))
            return 0
        rec = build(_ROOT, args.dist)
    except (CandidateError, bps.PaperSourceError, br.ReleaseError) as exc:
        print(f"paper_release_candidate: {exc}", file=sys.stderr)
        return 1
    (_ROOT / RECORD).write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n")
    (_ROOT / RENDERED).write_text(render(rec))
    print(f"wrote {RECORD} and {RENDERED}: candidate {rec['candidate']['commit'][:12]}, {rec['pdf']['pages']} pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
