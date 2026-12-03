"""Inspect the paper build at HEAD page by page and record it as a release candidate (D118).

    python3 scripts/paper_release_candidate.py           # after `make paper-source`; writes docs/PAPER-RC.{json,md}
    python3 scripts/paper_release_candidate.py --check   # offline: is the committed record still this paper's?
    python3 scripts/paper_release_candidate.py --status         # offline: write that answer into docs/HANDOFF.md
    python3 scripts/paper_release_candidate.py --check-status   # offline, in `make validate`: is it the answer written there?
    python3 scripts/paper_release_candidate.py --set-read-entry Dnnn   # offline: the read's entry was renumbered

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

A record of an older paper is allowed to exist; what is not allowed is a handoff that does
not say so (D139). `--status` writes, between two markers in `docs/HANDOFF.md`, whether the
paper at HEAD is the recorded one and, if not, which files moved. `--check-status` is in
`make validate` and fails when that block is not what `--status` would write now. So a paper
edit does not have to rebuild the candidate, which needs a TeX engine, but it does have to
rerun an offline command that makes the handoff call the record stale.

Three things a rebuilt record could still get wrong without any gate seeing it (D146):

- The record prints `CITATION.cff`'s and `.zenodo.json`'s version, date and DOI and holds the
  PDF's title and authors to them, so an edit to either file leaves it stale as a paper edit
  does. Both files are compared with the candidate commit's.
- The record names the decision entry that holds a read of the pages (by a program so far;
  `docs/PAPER-READ-COVERAGE.md` says by whom). A heading with
  that number existing is not enough: entries are renumbered when branches merge, and a
  renumbered heading would leave the record pointing at an unrelated entry. The entry has to
  name the candidate commit, which only an entry written for that build does. `--check`,
  `--check-status` and the test suite hold it; `--set-read-entry` repoints the record offline.
- "The pages read the same as the last candidate's" was a sentence in a decision entry. Each
  page's text, the footer stamp and the build commit aside, now has a digest in the record,
  and the record says which pages differ from the previous record's: from the previous
  record's own digests when it carries them, or from the previous PDF when `--previous-pdf`
  hands over a file with the digest that record names. Extracted text does not show a
  figure that changed without its text changing, so with that file on hand both PDFs are
  also drawn and compared pixel by pixel, and the record keeps the box each page's
  differences fall in.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_paper_source as bps  # noqa: E402
import build_release as br  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier-paper-rc/2"
# a record written before D146: no page text digests, and its read entry was held only to
# existing. Still readable, so the commit that brings the new rules in does not have to carry a
# rebuilt record; `build` writes SCHEMA only.
LEGACY_SCHEMA = "vernier-paper-rc/1"
RECORD = "docs/PAPER-RC.json"
RENDERED = "docs/PAPER-RC.md"
POPPLER = ("pdfinfo", "pdftotext", "pdffonts")
HANDOFF = "docs/HANDOFF.md"
STATUS_BEGIN = "<!-- paper-rc-status:begin (generated by scripts/paper_release_candidate.py --status; do not edit) -->"
STATUS_END = "<!-- paper-rc-status:end -->"

_STAMP_MACRO = re.compile(r"\\newcommand\{\\(vernier[A-Za-z]+)\}\{([^}]*)\}")
_SECTION = re.compile(r"\\section\{([^}]*)\}")
_DIGEST_ROW = re.compile(r"\\path\{([^}]+)\} & ([0-9{},]+) & \\texttt\{([0-9a-f]+)\} & \d+ \\\\")
_INDEX_ROW = re.compile(r"^\s*([A-Z])\s+(\d+)\s{2,}\S")
_PROV_ROW = re.compile(r"^\s*(Table|Figure) (\d+)\s+(\d+)\s+\S+\.tex\b")
_CAPTION = re.compile(r"^\s*(Table|Figure) (\d+):")
_FOOTER = re.compile(r"commit (\S+) · card (\S+)\s+(\d+)\s*$")
# what the record repeats from outside paper/: a change to any of these leaves it stale too
RECORDED_OUTSIDE_PAPER = ("MEASUREMENT_CARD.json", "CITATION.cff", ".zenodo.json")
REV_PLACEHOLDER = "<content-commit>"
# D202: the record names an entry and cannot know who the reader was. These two lines stand under
# either sentence about the entry, so the page never lets a named entry pass for a person's read.
READ_KIND_SENTENCES = (
    "A named entry is not a person's read: this record does not say who read which page.",
    "`docs/PAPER-READ-COVERAGE.md` does, a program's reads and a person's kept apart.",
)
RASTER_DPI = 100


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


def poppler_version() -> str:
    """`pdftotext -v` prints its version on stderr. Text digests are comparable within one."""
    out = subprocess.run(["pdftotext", "-v"], capture_output=True, text=True)
    first = (out.stderr or out.stdout).splitlines()
    return first[0].strip() if first else "unknown"


def page_text_digest(text: str, rev: str) -> str:
    """SHA-256 of a page's extracted text with what every rebuild changes taken out: the footer
    stamp line, and the content commit wherever the page prints it. Runs of white space are
    folded, since `pdftotext -layout` pads columns. Two builds whose pages read the same get
    the same digest; a changed word, number or page break does not."""
    lines = [re.sub(r"\s+", " ", ln.strip()) for ln in text.splitlines() if ln.strip()]
    if lines and _FOOTER.search(lines[-1]):
        lines = lines[:-1]
    body = "\n".join(lines)
    if rev:
        body = body.replace(rev, REV_PLACEHOLDER)
    return hashlib.sha256(body.encode()).hexdigest()


def _read_pgm(path: Path) -> tuple[int, int, bytes]:
    """A binary greyscale PGM as `pdftoppm -gray` writes it: width, height, one byte a pixel."""
    data = path.read_bytes()
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+(\d+)\s", data)
    if not m or int(m.group(3)) != 255:
        raise CandidateError(f"{path.name}: not an 8-bit binary PGM")
    width, height = int(m.group(1)), int(m.group(2))
    pixels = data[m.end():]
    if len(pixels) != width * height:
        raise CandidateError(f"{path.name}: {len(pixels)} pixel bytes for {width} x {height}")
    return width, height, pixels


def pixel_difference_box(a: tuple[int, int, bytes], b: tuple[int, int, bytes]) -> list[int] | None:
    """The smallest box [left, top, right, bottom) holding every pixel that differs between two
    pages of one size, None when none does. Pure: takes (width, height, pixels)."""
    if a[:2] != b[:2]:
        raise CandidateError(f"page rasters differ in size: {a[0]} x {a[1]} and {b[0]} x {b[1]}")
    width, height = a[0], a[1]
    left, top, right, bottom = width, height, 0, 0
    for y in range(height):
        ra, rb = a[2][y * width:(y + 1) * width], b[2][y * width:(y + 1) * width]
        if ra == rb:
            continue
        cols = [x for x in range(width) if ra[x] != rb[x]]
        left, right = min(left, cols[0]), max(right, cols[-1] + 1)
        top, bottom = min(top, y), y + 1
    return [left, top, right, bottom] if bottom else None


def raster_differences(ours: Path, theirs: Path) -> dict[str, Any]:
    """Both PDFs drawn by `pdftoppm` at one resolution and compared pixel by pixel. For each
    page that differs, the box that holds every differing pixel. Sees what the text comparison
    cannot: a figure or a rule that moved. It does not say what is in a box."""
    with tempfile.TemporaryDirectory() as tmp:
        boxes: dict[str, list[int]] = {}
        counts = []
        for name, pdf in (("a", ours), ("b", theirs)):
            _run("pdftoppm", "-r", str(RASTER_DPI), "-gray", str(pdf), str(Path(tmp) / name))
            counts.append(len(list(Path(tmp).glob(f"{name}-*.pgm"))))
        if counts[0] != counts[1]:
            return {"dpi": RASTER_DPI, "not_compared": f"{counts[0]} pages against {counts[1]}"}
        for mine in sorted(Path(tmp).glob("a-*.pgm")):
            n = int(mine.stem.split("-")[1])
            box = pixel_difference_box(_read_pgm(mine), _read_pgm(mine.with_name("b-" + mine.name[2:])))
            if box:
                boxes[str(n)] = box
    return {"dpi": RASTER_DPI, "pages": counts[0], "difference_boxes": boxes}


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
                "text_sha256": page_text_digest(text, rev),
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


def read_entry_exists(repo: Path, entry: str) -> bool:
    return bool(re.search(rf"^## {re.escape(entry)} ", (repo / "docs" / "DECISIONS.md").read_text(), re.M))


def read_entry_text(repo: Path, entry: str) -> str | None:
    """The entry from its heading to the next entry's heading, or None when there is none."""
    path = repo / "docs" / "DECISIONS.md"
    if not path.exists():
        return None
    m = re.search(rf"^## {re.escape(entry)} .*?(?=^## D\d{{3}} |\Z)", path.read_text(), re.M | re.S)
    return m.group(0) if m else None


def read_entry_problem(repo: Path, rec: dict[str, Any]) -> str | None:
    """What is wrong with the read the record names, or None. A record that names no read is
    not wrong: it renders as having none. A named entry has to exist and to name the candidate
    commit, so that a heading renumbered at a merge cannot leave the record pointing at an
    entry about something else (D146)."""
    entry = rec.get("page_read_entry")
    if entry is None:
        return None
    text = read_entry_text(repo, entry)
    if text is None:
        return f"{RECORD} names {entry} as the read of its pages; docs/DECISIONS.md has no such entry"
    commit = rec["candidate"]["commit"][:12]
    if rec.get("schema") != LEGACY_SCHEMA and commit not in text:
        return (
            f"{RECORD} names {entry} as the read of the pages built at {commit}; that entry does not "
            f"name {commit}. If the entry was renumbered, run "
            "`python3 scripts/paper_release_candidate.py --set-read-entry Dnnn`"
        )
    return None


def set_read_entry(repo: Path, entry: str) -> dict[str, Any]:
    """Offline. Repoint the committed record at a renumbered entry and re-render it. Nothing
    else in the record moves, and the entry has to be the one written for this candidate."""
    if not re.fullmatch(r"D\d{3}", entry):
        raise CandidateError(f"--set-read-entry {entry}: not an entry number")
    rec: dict[str, Any] = json.loads((repo / RECORD).read_text())
    rec["page_read_entry"] = entry
    if rec.get("schema") == LEGACY_SCHEMA:
        raise CandidateError(f"{RECORD} is a {LEGACY_SCHEMA} record; rebuild it with `make paper-rc READ={entry}`")
    problem = read_entry_problem(repo, rec)
    if problem:
        raise CandidateError(problem)
    (repo / RECORD).write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n")
    (repo / RENDERED).write_text(render(rec))
    return rec


# ── against the previous candidate ──────────────────────────────────────────────────────────


def compare_with_previous(
    previous: dict[str, Any] | None, pages: list[dict[str, Any]], *, commit: str, poppler: str,
    previous_pdf: Path | None = None, pdf: Path | None = None,
) -> dict[str, Any] | None:
    """Which pages' text differs from the previous record's candidate, the stamp aside.

    The previous record's per-page digests are used when it carries them and was read with the
    same poppler. A record from before D146 carries none; then `previous_pdf` has to be that
    record's PDF, by digest, and its pages are read here. With neither, the comparison is
    recorded as not made and why. A rerun at the commit the committed record already describes
    keeps that record's comparison: its previous candidate is the same one."""
    if previous is None:
        return None
    if previous["candidate"]["commit"] == commit:
        if previous_pdf is None:
            kept: dict[str, Any] | None = previous.get("compared_with_previous")
            return kept
        raise CandidateError("--previous-pdf: the committed record is already of this commit; its comparison stands")
    prev_commit = previous["candidate"]["commit"]
    out: dict[str, Any] = {"commit": prev_commit, "pdf_sha256": previous["pdf"]["sha256"]}
    if previous_pdf is not None:
        if br._sha256(previous_pdf.read_bytes()) != previous["pdf"]["sha256"]:
            raise CandidateError(
                f"--previous-pdf {previous_pdf}: not the PDF the committed record of {prev_commit[:12]} names "
                f"({previous['pdf']['sha256'][:16]}...)"
            )
        rev = previous["candidate"]["stamp_printed"]
        theirs = [page_text_digest(t, rev) for t in pdf_pages(previous_pdf)]
        out["source"] = "the previous candidate's PDF, matched to the previous record by SHA-256 and read here"
        if pdf is not None:
            out["raster"] = raster_differences(pdf, previous_pdf)
    else:
        theirs = [r.get("text_sha256") for r in previous["inspection"]["pages"]]
        if any(d is None for d in theirs):
            return {**out, "source": None, "not_compared": "the previous record carries no page text digests and its PDF was not given"}
        if previous.get("poppler") != poppler:
            return {**out, "source": None, "not_compared": f"the previous record was read with {previous.get('poppler')}, this one with {poppler}"}
        out["source"] = "the page text digests in the previous record"
    ours = [r["text_sha256"] for r in pages]
    out["pages"] = len(theirs)
    out["pages_whose_text_differs"] = [
        n + 1 for n in range(max(len(ours), len(theirs)))
        if n >= len(ours) or n >= len(theirs) or ours[n] != theirs[n]
    ]
    return out


def build(
    repo: Path, dist: Path, read_entry: str | None = None, previous_pdf: Path | None = None
) -> dict[str, Any]:
    if read_entry is not None and not (re.fullmatch(r"D\d{3}", read_entry) and read_entry_exists(repo, read_entry)):
        raise CandidateError(f"--read-entry {read_entry}: no such entry heading in docs/DECISIONS.md")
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
    poppler = poppler_version()
    committed = repo / RECORD
    previous = json.loads(committed.read_text()) if committed.exists() else None
    compared = compare_with_previous(
        previous, inspected["pages"], commit=commit, poppler=poppler, previous_pdf=previous_pdf, pdf=pdf
    )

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
        # the decision entry that records a read of this candidate's pages, if one was named; the
        # reader's kind is the ledger's to say (docs/PAPER-READ-LEDGER.json), not this record's
        "page_read_entry": read_entry,
        "poppler": poppler,
        "compared_with_previous": compared,
        "release_metadata": meta,
        "release_bundles": release_bundles(repo, commit),
        "actions_taken": {"tagged": False, "deposited": False, "uploaded": False, "version_renamed": False},
    }


def _render_raster(raster: dict[str, Any] | None) -> list[str]:
    if raster is None:
        return ["", "The two PDFs were not compared as drawn pages: the previous PDF was not on hand."]
    if raster.get("not_compared"):
        return ["", f"The two PDFs were not compared as drawn pages: {raster['not_compared']}."]
    boxes: dict[str, list[int]] = raster["difference_boxes"]
    out = [
        "",
        f"Both PDFs were also drawn at {raster['dpi']} dpi and compared pixel by pixel. "
        + (
            f"{len(boxes)} of {raster['pages']} pages differ somewhere; every differing pixel of a page is inside its box"
            if boxes
            else f"No pixel differs on any of the {raster['pages']} pages."
        ),
    ]
    if boxes:
        out += ["(left, top, right, bottom, in pixels from the top left corner):", ""]
        by_box: dict[tuple[int, ...], list[str]] = {}
        for page, box in sorted(boxes.items(), key=lambda kv: int(kv[0])):
            by_box.setdefault(tuple(box), []).append(page)
        out += ["| Box | Pages |", "|---|---|"]
        out += [f"| {', '.join(map(str, box))} | {', '.join(pages)} |" for box, pages in by_box.items()]
        out += ["", "A box says where the two builds differ, not what is there. The footer stamp is on every page."]
    return out


def _render_text_comparison(rec: dict[str, Any]) -> list[str]:
    """The page text digests and what they say against the previous candidate (D146)."""
    out: list[str] = [""]
    if all("text_sha256" in r for r in rec["inspection"]["pages"]):
        out += [
            "Each page's text has a digest in the `.json` (`inspection.pages[].text_sha256`): the",
            "SHA-256 of the text with the footer stamp and the content commit taken out and white",
            f"space folded, as {rec.get('poppler')} extracts it.",
        ]
    else:
        out += ["This record carries no page text digests."]
    out += ["", "## Against the previous candidate", ""]
    cmp_ = rec.get("compared_with_previous")
    if not cmp_:
        out += ["No earlier record was on disk when this one was written."]
    elif cmp_.get("not_compared"):
        out += [f"The previous record is of `{cmp_['commit'][:12]}`. Not compared: {cmp_['not_compared']}."]
    else:
        differ = cmp_["pages_whose_text_differs"]
        out += [
            f"The previous record is of `{cmp_['commit'][:12]}` (PDF SHA-256 `{cmp_['pdf_sha256']}`,",
            f"{cmp_['pages']} pages). Compared with: {cmp_['source']}.",
            "",
            (
                f"Pages whose text differs, the footer stamp and the content commit aside: {', '.join(map(str, differ))}."
                if differ
                else "No page's text differs, the footer stamp and the content commit aside."
            ),
            "The comparison is of extracted text. It does not see a figure whose drawing changed and",
            "whose text did not, or a change in spacing alone.",
        ]
        out += _render_raster(cmp_.get("raster"))
    return out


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
        "These are the checks a program can make. Whether a page reads well is not one of them.",
        (
            f"`docs/DECISIONS.md` {rec['page_read_entry']} is the entry this record names for a read of this candidate's pages."
            if rec.get("page_read_entry")
            else "No read of this candidate's pages, by a program or by a person, was named when the record was written."
        ),
        READ_KIND_SENTENCES[0],
        READ_KIND_SENTENCES[1],
        "",
        "| Page | Running header | Tables and figures captioned | Characters |",
        "|---|---|---|---|",
    ]
    for row in rec["inspection"]["pages"]:
        out.append(
            f"| {row['page']} | {row['header'] or '(title page)'} | {', '.join(row['captions']) or '-'} | {row['characters']} |"
        )
    if rec["schema"] != LEGACY_SCHEMA:
        out += _render_text_comparison(rec)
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
    if rec.get("schema") not in (SCHEMA, LEGACY_SCHEMA):
        raise CandidateError(f"{RECORD}: schema {rec.get('schema')!r}, expected {SCHEMA!r}")
    if not rendered_path.exists() or rendered_path.read_text() != render(rec):
        raise CandidateError(f"{RENDERED} is not the rendering of {RECORD}; run `make paper-rc`")
    commit = rec["candidate"]["commit"]
    result: dict[str, Any] = {"candidate": commit[:12], "rendering": "ok"}
    problem = read_entry_problem(repo, rec)
    if problem:
        raise CandidateError(problem)
    result["page_read_entry"] = rec.get("page_read_entry") or "none recorded"
    changed = changed_since(repo, commit)
    if changed is None:
        result["history"] = "the candidate commit is not in this clone; not compared"
        return result
    if changed:
        raise CandidateError(
            f"{RECORD} describes {commit[:12]}; since then "
            + ", ".join(changed)
            + " changed. The record is of an older paper: rebuild and run `make paper-rc`."
        )
    result["paper_at_head"] = "the candidate's, the build stamp aside"
    return result


def changed_since(repo: Path, commit: str) -> list[str] | None:
    """Paper sources, the card and the release metadata files that differ between the candidate
    commit and HEAD, the build stamp aside. None when this clone does not hold the candidate
    commit. The metadata files count because the record repeats them (D146)."""
    if not _git_ok(repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"):
        return None
    if not _git_ok(repo, "merge-base", "--is-ancestor", commit, "HEAD"):
        raise CandidateError(f"{RECORD}: candidate {commit[:12]} is not an ancestor of HEAD")
    changed = [
        f for f in _git(repo, "diff", "--name-only", commit, "HEAD", "--", "paper").splitlines()
        if f != f"paper/{bps.STAMP}"
    ]
    for rel in RECORDED_OUTSIDE_PAPER:
        if _git(repo, "diff", "--name-only", commit, "HEAD", "--", rel):
            changed.append(rel)
    return changed


# ── what the handoff says about the record ──────────────────────────────────────────────────


def status_block(repo: Path) -> str | None:
    """The text `docs/HANDOFF.md` has to carry between the markers. A function of the tree at
    HEAD and the record, not of HEAD's hash. None when the candidate commit is not in this
    clone, in which case nothing can be said and nothing is checked."""
    rec = json.loads((repo / RECORD).read_text())
    commit = rec["candidate"]["commit"]
    changed = changed_since(repo, commit)
    if changed is None:
        return None
    head = f"`docs/PAPER-RC.md` records the paper built at `{commit[:12]}`."
    if not changed:
        body = [
            f"{head} **The record is current:** `paper/`,",
            "`MEASUREMENT_CARD.json`, `CITATION.cff` and `.zenodo.json` at this commit are that",
            "commit's, the build stamp aside (`make check-paper-rc`).",
        ]
    else:
        body = [
            f"{head} **The record is stale:** it describes an older",
            "paper. Changed since: " + ", ".join(f"`{f}`" for f in changed) + ".",
            "The pages, digests and page numbers in the record are not this commit's until",
            "`make paper-rc` is rerun (needs tectonic and poppler) and the pages are read again.",
        ]
    return "\n".join([STATUS_BEGIN, *body, STATUS_END])


def _split_handoff(text: str) -> tuple[str, str, str]:
    if text.count(STATUS_BEGIN) != 1 or text.count(STATUS_END) != 1:
        raise CandidateError(f"{HANDOFF}: expected exactly one paper-rc-status block")
    before, rest = text.split(STATUS_BEGIN, 1)
    block, after = rest.split(STATUS_END, 1)
    return before, STATUS_BEGIN + block + STATUS_END, after


def write_status(repo: Path) -> str:
    want = status_block(repo)
    if want is None:
        raise CandidateError("the candidate commit is not in this clone; the status cannot be computed")
    before, _, after = _split_handoff((repo / HANDOFF).read_text())
    (repo / HANDOFF).write_text(before + want + after)
    return want


def check_status(repo: Path) -> str:
    """Fails when the handoff's statement about the record is not the one the tree supports."""
    _, have, _ = _split_handoff((repo / HANDOFF).read_text())
    problem = read_entry_problem(repo, json.loads((repo / RECORD).read_text()))
    if problem:
        raise CandidateError(problem)
    want = status_block(repo)
    if want is None:
        return "the candidate commit is not in this clone; the handoff's statement was not compared"
    if have != want:
        raise CandidateError(
            f"{HANDOFF} does not say what is true of {RECORD} at this commit. It should read:\n\n"
            f"{want}\n\nRun `make paper-rc-status` (offline), or `make paper-rc` to rebuild the candidate."
        )
    return "current" if "is current" in want else "stale, and the handoff says so"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="offline; write nothing")
    parser.add_argument("--status", action="store_true", help="offline; rewrite the status block in docs/HANDOFF.md")
    parser.add_argument("--check-status", action="store_true", help="offline; write nothing")
    parser.add_argument(
        "--read-entry", metavar="Dnnn", default=None,
        help="the docs/DECISIONS.md entry that records a read of this build's pages; who read is the ledger's to say",
    )
    parser.add_argument(
        "--set-read-entry", metavar="Dnnn", default=None,
        help="offline; repoint the committed record at the read's entry after it was renumbered",
    )
    parser.add_argument(
        "--previous-pdf", type=Path, default=None,
        help="the PDF of the candidate the committed record describes, to compare page texts with",
    )
    parser.add_argument("--dist", type=Path, default=_ROOT / "paper" / "dist")
    args = parser.parse_args(argv)
    try:
        if args.check:
            print(json.dumps(check(_ROOT), indent=2, sort_keys=True))
            return 0
        if args.status:
            print(write_status(_ROOT))
            return 0
        if args.check_status:
            print(f"paper release candidate record: {check_status(_ROOT)}")
            return 0
        if args.set_read_entry:
            rec = set_read_entry(_ROOT, args.set_read_entry)
            print(f"{RECORD}: the read of {rec['candidate']['commit'][:12]} is {args.set_read_entry}")
            return 0
        rec = build(_ROOT, args.dist, args.read_entry, args.previous_pdf)
    except (CandidateError, bps.PaperSourceError, br.ReleaseError) as exc:
        print(f"paper_release_candidate: {exc}", file=sys.stderr)
        return 1
    (_ROOT / RECORD).write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n")
    (_ROOT / RENDERED).write_text(render(rec))
    write_status(_ROOT)
    print(f"wrote {RECORD} and {RENDERED}: candidate {rec['candidate']['commit'][:12]}, {rec['pdf']['pages']} pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
