"""The paper in this tree: which of its pages a program has read, and which a person has not.

    python3 scripts/paper_read_debt.py --measure                 # read the PDF `make paper-source` built; write docs/PAPER-READ-DEBT.{json,md}
    python3 scripts/paper_read_debt.py --render                  # offline: rewrite both from the ledger, the record and the stored digests
    python3 scripts/paper_read_debt.py --check                   # offline: both files are what the ledger, the record and the tree give
    python3 scripts/paper_read_debt.py --draw DIR [--pages 6-9]  # draw pages of that PDF for a read, outside the tracked tree
    python3 scripts/paper_read_debt.py --read-block D195 --pages 6-9 --how "..."   # print a program's read for the ledger

`docs/PAPER-READ-COVERAGE.md` (D183) answers for the candidate record, `docs/PAPER-RC.json`.
After an integration merges an edit under `paper/` that record is of an older paper, it is not
rebuilt until the changed pages are read, and until then no file said which pages those are.
This one does, for the paper as it stands in the tree, without touching the record.

It keeps two columns apart and never adds them.

*A program's read.* A page counts as read by a program when a read of kind `program` in
`docs/PAPER-READ-LEDGER.json` recorded, for that page number, the page text digest the page has
now (`scripts/paper_release_candidate.py`, `page_text_digest`: the footer stamp and the content
commit are left out, so a rebuilt stamp moves nothing). The pages without one are what a
program still has to read before `make paper-rc` is worth running.

*A person's read.* A page counts as read by a person only through an attestation in
`reads_by_a_person`, which no program writes (`scripts/paper_read_coverage.py`,
`ledger_problems`). A program's read of a page takes nothing off this column.

What a row is not: the same words read under another page number are named beside the page
and counted for nothing, as the ledger's rule has it. The digests are of extracted text; a
figure redrawn with the same words in it keeps its digest.

`--measure` reads `paper/dist/` as `make paper-source` left it and refuses a build made from a
dirty tree, a build whose stamp was not checked, and a build of a paper that is not the one in
the tree now (the stamp file aside). `--read-block` prints and writes nothing; it refuses a
measurement that is not of the tree's paper and prints `reader_kind: program` only. `--draw`
refuses a directory git tracks files in. Needs poppler for `--measure` and `--draw`. Nothing
here builds, tags, deposits or uploads, and no value it writes is a result.

The record carries no boolean: a state is a word, and a set of pages is a list.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_paper_source as bps  # noqa: E402
import paper_read_coverage as cov  # noqa: E402
import paper_release_candidate as prc  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier-paper-read-debt/1"
RECORD = "docs/PAPER-READ-DEBT.json"
RENDERED = "docs/PAPER-READ-DEBT.md"
DRAW_DPI = 110
OF_THE_TREE = "of the paper in this tree"
OF_AN_EARLIER_PAPER = "of an earlier paper"
RECORDS_PAGE = "the candidate record's page"
NOT_RECORDS_PAGE = "not the candidate record's page"


class DebtError(RuntimeError):
    pass


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def paper_files(repo: Path) -> list[str]:
    """What the candidate record is a record of, the build stamp aside (`prc.changed_since`)."""
    tracked = [f for f in _git(repo, "ls-files", "--", "paper").splitlines() if f != f"paper/{bps.STAMP}"]
    return sorted(tracked) + [f for f in prc.RECORDED_OUTSIDE_PAPER if (repo / f).exists()]


def paper_content_digest(repo: Path) -> str:
    """One digest of the bytes of those files as they are in the working tree."""
    h = hashlib.sha256()
    for rel in paper_files(repo):
        h.update(rel.encode() + b"\0" + hashlib.sha256((repo / rel).read_bytes()).hexdigest().encode() + b"\n")
    return h.hexdigest()


def footer_rev(pages: list[str]) -> str:
    """The content commit the footers print. One build prints one."""
    revs = set()
    for page in pages:
        lines = [ln for ln in page.splitlines() if ln.strip()]
        m = prc._FOOTER.search(lines[-1]) if lines else None
        if m:
            revs.add(m.group(1))
    if len(revs) != 1:
        raise DebtError(f"the footers print {sorted(revs) or 'no'} content commit; expected exactly one")
    return revs.pop()


def machine_checks(pages: list[str]) -> dict[str, Any]:
    """Two of D183's measurements, taken on this build and kept as counts: whether each
    reference's "(Cited on p.)" note names the pages that cite it, and whether the printed cells
    of the paired-test and confusion tables agree with each other. Neither is a read."""
    notes, cells = cov.back_references(pages), cov.table_cells(pages)
    return {
        "reference_notes": {
            "references": notes["references"],
            "notes_that_name_the_pages_citing_them": notes["notes_that_agree"],
            "references_whose_note_differs": [r["reference"] for r in notes["rows"] if not r[cov.NOTE_KEY]],
        },
        "paired_test_and_confusion_tables": {
            "comparisons": cells["comparisons"],
            "comparisons_that_hold": cells["comparisons_that_hold"],
        },
    }


def measure_pages(pages: list[str], *, pdf_sha256: str, built_at: str, content_digest: str, poppler: str) -> dict[str, Any]:
    rev = footer_rev(pages)
    return {
        "built_at": built_at,
        "stamp_rev": rev,
        "pdf_sha256": pdf_sha256,
        "pages": len(pages),
        "poppler": poppler,
        "paper_content_sha256": content_digest,
        "page_text_sha256": {str(n): prc.page_text_digest(p, rev) for n, p in enumerate(pages, 1)},
        "machine_checks": machine_checks(pages),
    }


def built_pdf(repo: Path) -> tuple[Path, dict[str, Any]]:
    """The PDF `make paper-source` left under paper/dist/, if it is a build of the tree's paper."""
    dist = repo / "paper" / "dist"
    record = dist / bps.RECORD_NAME
    if not record.exists():
        raise DebtError(f"{record.relative_to(repo)} does not exist; run `make paper-source` first")
    source = json.loads(record.read_text())
    if source["dirty"] or not source["stamp"]["checked"]:
        raise DebtError("the build under paper/dist/ is of a dirty tree or an unchecked stamp; commit and run `make paper-source`")
    files = paper_files(repo)
    if _git(repo, "status", "--porcelain", "--", *files, f"paper/{bps.STAMP}"):
        raise DebtError("a paper file differs from HEAD; a measurement is of committed text")
    if _git(repo, "diff", "--name-only", source["commit"], "HEAD", "--", *files):
        raise DebtError(
            f"the build under paper/dist/ is of {source['commit'][:12]}, and the paper has changed since; run `make paper-source`"
        )
    pdf = dist / (source["archive"]["prefix"] + ".pdf")
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != source["pdf"]["sha256"]:
        raise DebtError(f"{pdf.name}: not the bytes the build recorded")
    return pdf, source


def measure(repo: Path) -> dict[str, Any]:
    missing = [t for t in ("pdftotext",) if not shutil.which(t)]
    if missing:
        raise DebtError("poppler is needed to read the PDF; pdftotext is not on PATH")
    pdf, source = built_pdf(repo)
    return measure_pages(
        prc.pdf_pages(pdf),
        pdf_sha256=source["pdf"]["sha256"],
        built_at=source["commit"],
        content_digest=paper_content_digest(repo),
        poppler=prc.poppler_version(),
    )


# ── the record ──────────────────────────────────────────────────────────────────────────────


def build(repo: Path, measured: dict[str, Any]) -> dict[str, Any]:
    ledger = cov._load(repo, cov.LEDGER)
    problems = cov.ledger_problems(repo, ledger)
    if problems:
        raise DebtError("the ledger is refused:\n  " + "\n  ".join(problems))
    rc = cov._load(repo, prc.RECORD)
    record_pages = {str(p["page"]): p["text_sha256"] for p in rc["inspection"]["pages"]}
    rows: list[dict[str, Any]] = []
    for page in sorted(measured["page_text_sha256"], key=int):
        digest = measured["page_text_sha256"][page]
        by = [
            {"entry": r["entry"], "reader_kind": r["reader_kind"], "build": r["candidate"][:7]}
            for r in ledger["reads"]
            if r["page_text_sha256"].get(page) == digest
        ]
        elsewhere = [
            {"entry": r["entry"], "reader_kind": r["reader_kind"], "build": r["candidate"][:7], "as_page": int(p)}
            for r in ledger["reads"]
            for p, d in r["page_text_sha256"].items()
            if d == digest and p != page
        ]
        rows.append(
            {
                "page": int(page),
                "words": RECORDS_PAGE if record_pages.get(page) == digest else NOT_RECORDS_PAGE,
                "read_at_reading_size_by": by,
                "same_words_read_under_another_page_number": elsewhere,
            }
        )

    def pages_where(kind: str, *, read: str) -> list[int]:
        out: list[int] = []
        for r in rows:
            has = any(b["reader_kind"] == kind for b in r["read_at_reading_size_by"])
            if has == (read == "read"):
                out.append(r["page"])
        return out

    return {
        "schema": SCHEMA,
        "what": (
            "Which pages of the paper in the tree a program has read at reading size and which a person has not, "
            "by page text digest against docs/PAPER-READ-LEDGER.json. Not a candidate record and not a result."
        ),
        "candidate_record": {"commit": rc["candidate"]["commit"], "pdf_sha256": rc["pdf"]["sha256"], "pages": rc["pdf"]["pages"]},
        "measurement_is": OF_THE_TREE if measured["paper_content_sha256"] == paper_content_digest(repo) else OF_AN_EARLIER_PAPER,
        "summary": {
            "pages": len(rows),
            "pages_whose_words_are_not_the_candidate_records": [r["page"] for r in rows if r["words"] == NOT_RECORDS_PAGE],
            "pages_read_by_a_program": pages_where("program", read="read"),
            "pages_no_program_has_read": pages_where("program", read="not read"),
            "pages_read_by_a_person": pages_where("person", read="read"),
            "pages_no_person_has_read": pages_where("person", read="not read"),
            "attestations_by_a_person_in_the_ledger": len(ledger.get("reads_by_a_person", [])),
        },
        "pages": rows,
        "measured": measured,
    }


def _ranges(pages: list[int]) -> str:
    if not pages:
        return "none"
    runs: list[list[int]] = []
    for p in pages:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return ", ".join(str(a) if a == b else f"{a} to {b}" for a, b in runs)


def render(rec: dict[str, Any]) -> str:
    s, m, c = rec["summary"], rec["measured"], rec["candidate_record"]
    n, k = s["pages"], m["machine_checks"]
    lines = [
        "# The paper in this tree: what a program has read, and what a person has not",
        "",
        f"Generated by `scripts/paper_read_debt.py` from `{cov.LEDGER}`, `{prc.RECORD}` and a build of the",
        "paper; do not edit. No number here is a result. `docs/PAPER-READ-COVERAGE.md` is the same question",
        "asked of the candidate record; this file asks it of the paper the tree holds, which the record",
        "may not describe.",
        "",
        f"Measured on the PDF `make paper-source` built at `{m['built_at'][:12]}` (stamp `{m['stamp_rev']}`,",
        f"{m['pages']} pages, SHA-256 `{m['pdf_sha256']}`, {m['poppler']}).",
    ]
    if rec["measurement_is"] == OF_THE_TREE:
        lines += [
            "**The measurement is of the paper in this tree:** `paper/` (the build stamp aside),",
            "`MEASUREMENT_CARD.json`, `CITATION.cff` and `.zenodo.json` are the files that build was made from.",
        ]
    else:
        lines += [
            "**The measurement is of an earlier paper.** A file under `paper/` (the build stamp aside), the card,",
            "`CITATION.cff` or `.zenodo.json` has changed since that build, so the pages below are not this tree's",
            "until `make paper-source` and `make paper-read-debt MEASURE=1` are run again.",
        ]
    lines += [
        f"The candidate record (`{prc.RECORD}`) is of `{c['commit'][:12]}`, {c['pages']} pages.",
        "Pages whose words are not that record's page of the same number: "
        + _ranges(s["pages_whose_words_are_not_the_candidate_records"])
        + ".",
        "",
        "The two sections below are two different things and are not added together.",
        "",
        "## Read by a program",
        "",
        f"- Pages a program has read at reading size, with the words the page prints now: **{len(s['pages_read_by_a_program'])} of {n}**"
        f" ({_ranges(s['pages_read_by_a_program'])}).",
        f"- Pages no program has read with these words: **{len(s['pages_no_program_has_read'])} of {n}**"
        f" ({_ranges(s['pages_no_program_has_read'])}).",
        "",
        "A program's read can find a wrong word. It cannot say the paper is the one its authors mean to",
        "sign, and it is by a program of the kind that wrote most of the text.",
        "",
        "## Read by a person",
        "",
        f"- Pages a person has read: **{len(s['pages_read_by_a_person'])} of {n}**.",
        f"- Pages no person has read: **{len(s['pages_no_person_has_read'])} of {n}** ({_ranges(s['pages_no_person_has_read'])}).",
        "",
    ]
    if not s["pages_read_by_a_person"]:
        lines += [
            "**No person has read any page of this paper, and nothing a program did above changes that.**",
        ]
    lines += [
        "A person's read enters the ledger only as that person's attestation (`docs/PAPER-READ.md`, \"A read by a",
        f"person\"); the ledger holds {s['attestations_by_a_person_in_the_ledger']}. No program writes one.",
        "",
        "## Page by page",
        "",
        "| Page | Words | Read at reading size by | Same words read under another page number (counts for nothing) |",
        "|---|---|---|---|",
    ]
    for r in rec["pages"]:
        by = ", ".join(f"{b['entry']} ({b['reader_kind']}, on `{b['build']}`)" for b in r["read_at_reading_size_by"]) or "**nobody**"
        other = ", ".join(
            f"{b['entry']} ({b['reader_kind']}, as page {b['as_page']} of `{b['build']}`)" for b in r["same_words_read_under_another_page_number"]
        )
        lines.append(f"| {r['page']} | {r['words']} | {by} | {other} |")
    lines += [
        "",
        "## Machine checks of this build",
        "",
        f"- **Reference notes.** {k['reference_notes']['notes_that_name_the_pages_citing_them']} of {k['reference_notes']['references']}"
        " \"(Cited on p.)\" notes name exactly the pages whose text cites the reference"
        + (f"; not reference {', '.join(map(str, k['reference_notes']['references_whose_note_differs']))}" if k["reference_notes"]["references_whose_note_differs"] else "")
        + ".",
        f"- **The paired-test and confusion tables, cell against cell.** {k['paired_test_and_confusion_tables']['comparisons_that_hold']} of"
        f" {k['paired_test_and_confusion_tables']['comparisons']} comparisons hold (`scripts/paper_read_coverage.py`, `table_cells`):"
        " the printed cells agree with each other, which is not a check against a result file.",
        "",
        "A machine check is not a read.",
        "",
        "## What this is not",
        "",
        "Not a candidate record: `make paper-rc` writes that, at a head, after the pages are read. Not a",
        "read: a row says a read exists, and the read is in `docs/PAPER-READ.md`. Not a check of any number",
        "against its result file (`make check-prose-figures` is). A page's digest is of its extracted",
        "text, so it does not see a figure redrawn with the same words in it.",
        "",
    ]
    return "\n".join(lines)


def write(repo: Path, rec: dict[str, Any]) -> None:
    text = json.dumps(rec, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    (repo / RECORD).write_text(text)
    (repo / RENDERED).write_text(render(json.loads(text)))


def no_boolean(obj: Any, at: str = "") -> list[str]:
    """Where the record holds a boolean. It is meant to hold none."""
    if isinstance(obj, bool):
        return [at]
    if isinstance(obj, dict):
        return [x for k, v in obj.items() for x in no_boolean(v, f"{at}.{k}" if at else k)]
    if isinstance(obj, list):
        return [x for i, v in enumerate(obj) for x in no_boolean(v, f"{at}[{i}]")]
    return []


def check(repo: Path) -> dict[str, Any]:
    stored = cov._load(repo, RECORD)
    fresh = build(repo, stored["measured"])
    problems = []
    if fresh != stored:
        keys = sorted(k for k in set(fresh) | set(stored) if fresh.get(k) != stored.get(k))
        problems.append(
            f"{RECORD} is not what the ledger, the candidate record and the tree give now (differs in: {', '.join(keys)}); "
            "run `make paper-read-debt` (offline), or `make paper-source` and `make paper-read-debt MEASURE=1` after a paper edit"
        )
    if (repo / RENDERED).read_text() != render(stored):
        problems.append(f"{RENDERED} is not the rendering of {RECORD}")
    if no_boolean(stored):
        problems.append(f"{RECORD} holds a boolean at {', '.join(no_boolean(stored)[:3])}")
    return {"problems": problems, "record": fresh}


# ── help for the reader: pages to look at, and the block a read leaves in the ledger ────────


def parse_pages(spec: str, last: int) -> list[int]:
    pages: set[int] = set()
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        lo, hi = int(a), int(b or a)
        if not 1 <= lo <= hi <= last:
            raise DebtError(f"--pages {spec}: {part.strip()} is not within 1 to {last}")
        pages.update(range(lo, hi + 1))
    return sorted(pages)


def draw(repo: Path, out: Path, spec: str | None) -> list[int]:
    """Draw pages of the built PDF, and their extracted text, into a directory git holds nothing in."""
    for tool in ("pdftoppm", "pdftotext"):
        if not shutil.which(tool):
            raise DebtError(f"poppler is needed to draw the pages; {tool} is not on PATH")
    out = out.resolve()
    if out == repo.resolve() or (out.is_relative_to(repo.resolve()) and _git(repo, "ls-files", "--", str(out)).strip()):
        raise DebtError(f"{out} holds tracked files; pages are drawn outside the tracked tree (scratch/ is ignored)")
    pdf, _ = built_pdf(repo)
    rec = build(repo, measure(repo))
    pages = parse_pages(spec, rec["summary"]["pages"]) if spec else rec["summary"]["pages_no_program_has_read"]
    out.mkdir(parents=True, exist_ok=True)
    for p in pages:
        subprocess.run(["pdftoppm", "-r", str(DRAW_DPI), "-png", "-f", str(p), "-l", str(p), str(pdf), str(out / "page")], check=True)
        text = subprocess.run(["pdftotext", "-layout", "-f", str(p), "-l", str(p), str(pdf), "-"], check=True, capture_output=True, text=True)
        (out / f"page-{p:02d}.txt").write_text(text.stdout)
    return pages


def read_block(repo: Path, entry: str, spec: str, how: str) -> dict[str, Any]:
    """What a program's read of these pages leaves in the ledger. The digests are the stored
    measurement's, so none is typed. Printed, not written: the reader adds it with the entry."""
    stored = cov._load(repo, RECORD)
    rec = build(repo, stored["measured"])
    if rec["measurement_is"] != OF_THE_TREE:
        raise DebtError("the stored measurement is of an earlier paper; a read is recorded against the pages that were read")
    if not prc.read_entry_exists(repo, entry):
        raise DebtError(f"{entry}: no such entry heading in docs/DECISIONS.md; the read is recorded with its entry")
    m = stored["measured"]
    pages = parse_pages(spec, m["pages"])
    return {
        "entry": entry,
        "candidate": m["built_at"],
        "pdf_sha256": m["pdf_sha256"],
        "reader_kind": "program",
        "pages_at_reading_size": pages,
        "how": how,
        "page_text_sha256": {str(p): m["page_text_sha256"][str(p)] for p in pages},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--measure", action="store_true")
    g.add_argument("--render", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--draw", metavar="DIR", type=Path)
    g.add_argument("--read-block", metavar="ENTRY")
    ap.add_argument("--pages")
    ap.add_argument("--how")
    args = ap.parse_args(argv)
    try:
        if args.check:
            res = check(_ROOT)
            for p in res["problems"]:
                print(f"FAIL: {p}", file=sys.stderr)
            s = res["record"]["summary"]
            print(
                f"paper read debt ({res['record']['measurement_is']}): of {s['pages']} pages, a program has not read "
                f"{len(s['pages_no_program_has_read'])} and a person has not read {len(s['pages_no_person_has_read'])}"
            )
            return 1 if res["problems"] else 0
        if args.draw:
            pages = draw(_ROOT, args.draw, args.pages)
            print(f"drew {len(pages)} page(s) at {DRAW_DPI} dpi into {args.draw}: {_ranges(pages)}")
            return 0
        if args.read_block:
            if not args.pages or not args.how:
                raise DebtError("--read-block needs --pages and --how")
            print(json.dumps(read_block(_ROOT, args.read_block, args.pages, args.how), indent=2, ensure_ascii=False))
            return 0
        measured = measure(_ROOT) if args.measure else cov._load(_ROOT, RECORD)["measured"]
        rec = build(_ROOT, measured)
        write(_ROOT, rec)
        print(json.dumps({"measurement_is": rec["measurement_is"], **rec["summary"]}, indent=2))
        return 0
    except (DebtError, cov.CoverageError, prc.CandidateError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
