"""Which pages of the paper candidate have been read, by what, and which listed defects a
program can decide.

    python3 scripts/paper_read_coverage.py --measure PDF   # read the candidate PDF; write docs/PAPER-READ-COVERAGE.{json,md}
    python3 scripts/paper_read_coverage.py --render        # offline: rewrite both from the ledger and the stored measurements
    python3 scripts/paper_read_coverage.py --check         # offline: both files are what the ledger, the measurements and the tree give

Two things are kept apart here that `docs/PAPER-READ.md` keeps in prose.

A *read* is somebody looking at a page. `docs/PAPER-READ-LEDGER.json` lists the reads, typed:
the decision entry, the candidate, the kind of reader, the pages looked at at reading size, and
the page text digest (`scripts/paper_release_candidate.py`, `page_text_digest`) of each such
page as the candidate record of that read gave it. A page of the present candidate counts as
read at reading size by a read only if that digest is the present record's: the same words on
the same page. Every reader so far is a program. The ledger has a list for reads by a person
and this script never writes to it; `--check` refuses a ledger whose reads name a person
without an attestation in that list, and refuses an attestation without a named person, a
date, the PDF's SHA-256 and a decision entry that contains that SHA-256.

A *machine check* is a measurement of the PDF or of the source that a program can repeat and
that does not depend on anybody's eye: which heading the running header prints against which
headings are on the page, how far down the page the text reaches, on which page a float sits
against the page that first refers to it, whether a reference's "(Cited on p.)" note names the
pages that cite it, whether the printed cells of Tables 12 and 14 agree with each other and
with the exact test the caption names, and whether a sentence listed as a defect is still in
`paper/vernier.tex`. `--measure` takes the first five from the PDF and stores them with the
PDF's SHA-256; the last is taken from the tree at every run.

Neither is the other. A machine check says a measurable thing is so. It does not say a
sentence reads well, that a figure is legible to a person, or that a claim should be made.
The ledger says of every listed defect which kind of question it is.

`--measure` refuses a PDF whose SHA-256 is not the candidate record's (`docs/PAPER-RC.json`,
`pdf.sha256`). Needs poppler (`pdftotext`). Nothing here builds, tags, deposits or uploads.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_paper_source as bps  # noqa: E402
import paper_release_candidate as prc  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier-paper-read-coverage/2"
# The two booleans schema /1 wrote as `agree` and `still_there` (D188). Each name now says what
# was compared and of what: a dated record's boolean is admitted by its key
# (`scripts/check_registered_boundaries.py`, rule 19), and a key that names nothing is admitted
# for anything. The values are what they were; `stored_measurements` renames a /1 measurement's key.
NOTE_KEY = "note_names_the_pages_citing_it"
DEFECT_KEY = "defect_still_there"
LEGACY_KEYS = {"agree": NOTE_KEY, "still_there": DEFECT_KEY}
LEDGER_SCHEMA = "vernier-paper-read-ledger/1"
LEDGER = "docs/PAPER-READ-LEDGER.json"
RECORD = "docs/PAPER-READ-COVERAGE.json"
RENDERED = "docs/PAPER-READ-COVERAGE.md"
READER_KINDS = ("program", "person")
QUESTION_KINDS = ("source_phrase", "generated_order", "pdf_measure", "other_documents", "appearance", "wording")
MACHINE_KINDS = ("source_phrase", "generated_order", "pdf_measure", "other_documents")
UNNUMBERED = ("Appendix index", "References")
ATTESTATION_KEYS = ("name", "date", "pdf_sha256", "pages", "decision_entry", "statement")

_BIB_ENTRY = re.compile(r"^\s*\[(\d+)\]\s")
_CITED = re.compile(r"\(Cited on pp?\. ([0-9, and]+)\.\)")
_CITE = re.compile(r"\[(\d+(?:, ?\d+)*)\]")
_CAPTION = re.compile(r"^\s*(Table|Figure) (\d+):")
_T12_ROW = re.compile(
    r"^\s*(gemini-2\.5-flash|Qwen3-VL)\s+(.+?)\s+(\d+)\s+(\d+):(\d+)\s+([+−-][\d.]+)\s+([\d.]+)\s+(\d+):(\d+)\s+([+−-][\d.]+)\s+([\d.]+)\s*$"
)
_T14_ROW = re.compile(r"^\s*(Egocentric-10K|EPIC-KITCHENS-100|Ego4D)\s+(gemini-2\.5-flash|Qwen3-VL)((?:\s+\d+){14})\s*$")


class CoverageError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(repo: Path, rel: str) -> dict[str, Any]:
    out: dict[str, Any] = json.loads((repo / rel).read_text())
    return out


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", prc._plain(text)).strip()


# ── measurements of the PDF ─────────────────────────────────────────────────────────────────


def section_titles(tex: str) -> list[str]:
    """Every heading the paper sets with `\\section`, numbered or lettered as printed."""
    body = bps._strip_comments(tex)
    main, _, tail = body.partition("\\appendix")
    numbered = [t for t in prc._SECTION.findall(main) if not t.startswith("\\@")]
    out = [f"{i + 1} {prc._detex(t)}" for i, t in enumerate(numbered)]
    out += [f"{chr(ord('A') + i)} {prc._detex(t)}" for i, t in enumerate(prc._SECTION.findall(tail))]
    return out + list(UNNUMBERED)


def headings_on_page(page: str, titles: list[str]) -> list[str]:
    """The numbered headings that begin on the page: a line that is the heading and nothing else."""
    found = []
    lines = [_norm(ln) for ln in page.splitlines()[1:] if ln.strip()]
    for i, flat in enumerate(lines):
        # a long heading is set on two lines
        two = f"{flat} {lines[i + 1]}" if i + 1 < len(lines) else flat
        if flat in titles:
            found.append(flat)
        elif two in titles:
            found.append(two)
    return found


def header_of(page: str) -> str:
    """The right-hand running header: what follows the short title on the first line."""
    first = next((ln for ln in page.splitlines() if ln.strip()), "")
    parts = re.split(r"\s{3,}", first.strip(), maxsplit=1)
    return _norm(parts[1]) if len(parts) == 2 and parts[0].startswith("When a Model Judge") else ""


def running_headers(pages: list[str], titles: list[str]) -> list[dict[str, Any]]:
    """Per page: the header printed, the headings that begin on it, and the heading in force at
    its top. `differs` is true where the header is not the only section on the page."""
    out = []
    in_force = ""
    for n, page in enumerate(pages, 1):
        begun = headings_on_page(page, titles)
        header = header_of(page)
        on_page = ([in_force] if in_force and not _starts_with_heading(page, begun) else []) + begun
        out.append(
            {
                "page": n,
                "header": header,
                "in_force_at_top": in_force,
                "headings_begun": begun,
                "sections_on_page": on_page,
                "header_is_the_only_section_on_the_page": bool(header) and on_page == [header],
            }
        )
        if begun:
            in_force = begun[-1]
    return out


def _starts_with_heading(page: str, begun: list[str]) -> bool:
    body = [_norm(ln) for ln in page.splitlines()[1:] if ln.strip()]
    return bool(begun) and bool(body) and begun[0].startswith(body[0])


def page_fill(pdf: Path) -> list[dict[str, Any]]:
    """Per page: how far down the text block the lowest printed word above the footer reaches,
    as a share of the block's height. The block is the span, over all pages, from the highest
    word below the running header to the lowest word above the footer."""
    xml = prc._run("pdftotext", "-bbox", str(pdf), "-")
    root = ET.fromstring(re.sub(r'\sxmlns="[^"]+"', "", xml, count=1))
    spans = []
    for page in root.iter("page"):
        height = float(page.get("height", "0"))
        words = [(float(w.get("yMin", "0")), float(w.get("yMax", "0")), w.text or "") for w in page.iter("word")]
        footer_top = min((y0 for y0, _, t in words if t == "commit" and y0 > 0.9 * height), default=height)
        header_bottom = max((y1 for y0, y1, _ in words if y1 < 0.09 * height), default=0.0)
        body = [(y0, y1) for y0, y1, _ in words if y0 >= header_bottom and y1 <= footer_top]
        spans.append((min(y0 for y0, _ in body), max(y1 for _, y1 in body)) if body else None)
    top = min(s[0] for s in spans if s)
    bottom = max(s[1] for s in spans if s)
    return [
        {"page": n, "share_of_text_block_filled": round((s[1] - top) / (bottom - top), 2) if s else 0.0}
        for n, s in enumerate(spans, 1)
    ]


def float_placement(pages: list[str], first_appendix_page: int) -> list[dict[str, Any]]:
    """Per table and figure: the page its caption is on and the first page whose text refers to
    it outside a caption line. A float `before_first_reference` is on an earlier page than
    anything that mentions it."""
    caption_page: dict[str, int] = {}
    first_ref: dict[str, int] = {}
    for n, page in enumerate(pages, 1):
        for line in page.splitlines():
            m = _CAPTION.match(line)
            if m:
                caption_page.setdefault(f"{m.group(1)} {m.group(2)}", n)
                line = line[m.end() :]
            for kind, num in re.findall(r"\b(Table|Figure) (\d+)\b", line):
                first_ref.setdefault(f"{kind} {num}", n)
    out = []
    for item in sorted(caption_page, key=lambda s: (s.split()[0], int(s.split()[1]))):
        ref = first_ref.get(item)
        out.append(
            {
                "item": item,
                "caption_page": caption_page[item],
                "first_reference_page": ref,
                "pages_after_first_reference": None if ref is None else caption_page[item] - ref,
                "in_main_text": caption_page[item] < first_appendix_page,
            }
        )
    return out


def back_references(pages: list[str]) -> dict[str, Any]:
    """Each reference's "(Cited on p.)" note against the pages whose text cites its number.

    A bracket that holds a nought is an interval, not a citation, and is skipped; so is every
    bracket on a page of the reference list itself."""
    entries: dict[int, str] = {}
    first_bib_page = None
    current = None
    for n, page in enumerate(pages, 1):
        if header_of(page) != "References":
            continue
        for line in page.splitlines()[1:]:
            m = _BIB_ENTRY.match(line)
            if m and (current is None or int(m.group(1)) == current + 1):
                current = int(m.group(1))
                first_bib_page = first_bib_page or n
                entries[current] = ""
            if current is not None and not prc._FOOTER.search(line):
                entries[current] += " " + line.strip()
    cited_on: dict[int, set[int]] = {k: set() for k in entries}
    for n, page in enumerate(pages, 1):
        body = page
        if first_bib_page and n >= first_bib_page:
            lines = page.splitlines()
            cut = next((i for i, ln in enumerate(lines) if _BIB_ENTRY.match(ln)), len(lines))
            body = "\n".join(lines[:cut])
        for group in _CITE.findall(body):
            nums = [int(x) for x in group.split(",")]
            if 0 in nums:
                continue
            for k in nums:
                if k in cited_on:
                    cited_on[k].add(n)
    rows = []
    for k in sorted(entries):
        m = _CITED.search(_norm(entries[k]))
        printed = sorted(int(x) for x in re.findall(r"\d+", m.group(1))) if m else []
        found = sorted(cited_on[k])
        rows.append({"reference": k, "note_names_pages": printed, "pages_citing_it": found, NOTE_KEY: printed == found})
    return {"references": len(rows), "notes_that_agree": sum(r[NOTE_KEY] for r in rows), "rows": rows}


def _mcnemar_exact(a: int, b: int) -> float:
    n, k = a + b, max(a, b)
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(k, n + 1)) / 2**n
    return float(min(1.0, 2 * tail))


def _agrees(printed: str, value: float) -> bool:
    """The printed string is the value, to the number of decimals printed."""
    decimals = len(printed.split(".")[1]) if "." in printed else 0
    return bool(abs(float(printed.replace("−", "-")) - value) <= 0.5 * 10 ** (-decimals) + 1e-12)


def table_cells(pages: list[str]) -> dict[str, Any]:
    """Tables 12 and 14 as printed, recomputed from their own cells. Not a check against any
    result file: `scripts/check_prose_figures.py` and the generator's tests are that."""
    t12: list[dict[str, Any]] = []
    t14: list[dict[str, Any]] = []
    for page in pages:
        for line in page.splitlines():
            m = _T12_ROW.match(line)
            if m:
                judge, scope, n = m.group(1), m.group(2).strip(), int(m.group(3))
                row: dict[str, Any] = {"judge": judge, "scope": scope, "n": n}
                for task, off in (("hand_ge1", 4), ("manipulation", 8)):
                    over, under, net, p = int(m.group(off)), int(m.group(off + 1)), m.group(off + 2), m.group(off + 3)
                    row[task] = {
                        "over": over,
                        "under": under,
                        "net_printed": net.replace("−", "-"),
                        "p_printed": p,
                        "net_is_the_difference_over_n": _agrees(net, 100.0 * (over - under) / n),
                        "p_is_the_exact_test_of_the_counts": _agrees(p, _mcnemar_exact(over, under)),
                    }
                t12.append(row)
            m = _T14_ROW.match(line)
            if m:
                cells = [int(x) for x in m.group(3).split()]
                n, hand, manip = cells[0], cells[1:10], cells[10:]
                # hand cells are judge row x rater column: 00 01 02 10 11 12 20 21 22
                t14.append(
                    {
                        "corpus": m.group(1),
                        "judge": m.group(2),
                        "n": n,
                        "hand_cells_sum_to_n": sum(hand) == n,
                        "manipulation_cells_sum_to_n": sum(manip) == n,
                        "hand_ge1": {"over": hand[3] + hand[6], "under": hand[1] + hand[2]},
                        "manipulation": {"over": manip[2], "under": manip[1]},
                    }
                )
    cross = []
    for r14 in t14:
        r12 = next((r for r in t12 if r["judge"] == r14["judge"] and r["scope"] == r14["corpus"]), None)
        cross.append(
            {
                "corpus": r14["corpus"],
                "judge": r14["judge"],
                "table_12_row_found": r12 is not None,
                "discordant_counts_agree": r12 is not None
                and all(
                    (r12[t]["over"], r12[t]["under"]) == (r14[t]["over"], r14[t]["under"]) and r12["n"] == r14["n"]
                    for t in ("hand_ge1", "manipulation")
                ),
            }
        )
    pooled = []
    for judge in sorted({r["judge"] for r in t12}):
        rows = {r["scope"]: r for r in t12 if r["judge"] == judge}
        for whole, parts in (("pooled", ("Egocentric-10K", "EPIC-KITCHENS-100", "Ego4D")), ("pooled", ("first batch", "second batch"))):
            if whole in rows and all(p in rows for p in parts):
                ok = rows[whole]["n"] == sum(rows[p]["n"] for p in parts) and all(
                    rows[whole][t][side] == sum(rows[p][t][side] for p in parts)
                    for t in ("hand_ge1", "manipulation")
                    for side in ("over", "under")
                )
                pooled.append({"judge": judge, "parts": list(parts), "parts_sum_to_pooled": ok})
    checks = (
        [r[t][k] for r in t12 for t in ("hand_ge1", "manipulation") for k in ("net_is_the_difference_over_n", "p_is_the_exact_test_of_the_counts")]
        + [r[k] for r in t14 for k in ("hand_cells_sum_to_n", "manipulation_cells_sum_to_n")]
        + [c["discordant_counts_agree"] for c in cross]
        + [p["parts_sum_to_pooled"] for p in pooled]
    )
    return {
        "table_12_rows": len(t12),
        "table_14_rows": len(t14),
        "comparisons": len(checks),
        "comparisons_that_hold": sum(checks),
        "table_12": t12,
        "table_14": t14,
        "table_14_against_table_12": cross,
        "table_12_parts_against_pooled": pooled,
    }


def measure(repo: Path, pdf: Path) -> dict[str, Any]:
    rc = _load(repo, prc.RECORD)
    digest = _sha256(pdf)
    if digest != rc["pdf"]["sha256"]:
        raise CoverageError(
            f"{pdf} has SHA-256 {digest}; {prc.RECORD} records {rc['pdf']['sha256']} for the candidate "
            f"{rc['candidate']['commit'][:7]}. Build the candidate (`make paper-source` at that commit) and pass its PDF."
        )
    pages = prc.pdf_pages(pdf)
    rev = rc["candidate"]["stamp_printed"]
    tex = subprocess.run(
        ["git", "show", f"{rc['candidate']['commit']}:paper/vernier.tex"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout
    return {
        "candidate": rc["candidate"]["commit"],
        "pdf_sha256": digest,
        "poppler": prc.poppler_version(),
        "pages": len(pages),
        "page_text_sha256": {str(n): prc.page_text_digest(p, rev) for n, p in enumerate(pages, 1)},
        "running_headers": running_headers(pages, section_titles(tex)),
        "page_fill": page_fill(pdf),
        "float_placement": float_placement(
            pages, next((n for n, p in enumerate(pages, 1) if header_of(p) == "Appendix index"), len(pages) + 1)
        ),
        "back_references": back_references(pages),
        "table_cells": table_cells(pages),
    }


# ── the ledger ──────────────────────────────────────────────────────────────────────────────


def attestation_shape_problems(repo: Path, a: Any, label: str, candidate_pages: int) -> list[str]:
    """Every shape and provenance rule of one attestation, except its pairing with a read.

    This is the executable schema named in the person-read owner packet. Passing it means only
    that the object is well formed and points at a decision entry that contains the same name
    and PDF digest; it is not evidence that the named person read a page."""
    out: list[str] = []
    if not isinstance(a, dict):
        return [f"{label} must be an object"]
    missing = [k for k in ATTESTATION_KEYS if not a.get(k)]
    if missing:
        return [f"{label} lacks {', '.join(missing)}"]
    extra = sorted(set(a) - set(ATTESTATION_KEYS))
    if extra:
        out.append(f"{label} holds keys outside the attestation schema: {', '.join(extra)}")
    if not isinstance(a["name"], str) or not a["name"].strip():
        out.append(f"{label}: name must be a non-empty string")
    if not isinstance(a["date"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a["date"]):
        out.append(f"{label}: date must be YYYY-MM-DD")
    else:
        try:
            date.fromisoformat(a["date"])
        except ValueError:
            out.append(f"{label}: date must be a real calendar date")
    if not isinstance(a["pdf_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", a["pdf_sha256"]):
        out.append(f"{label}: pdf_sha256 must be 64 lowercase hexadecimal characters")
    pages = a["pages"]
    if not isinstance(pages, list) or not pages or any(not isinstance(p, int) or isinstance(p, bool) for p in pages):
        out.append(f"{label}: pages must be a non-empty list of integer page numbers")
    elif len(set(pages)) != len(pages):
        out.append(f"{label}: pages must not repeat a page")
    elif candidate_pages and any(p < 1 or p > candidate_pages for p in pages):
        out.append(f"{label}: pages must be pages 1 to {candidate_pages} of the candidate PDF")
    if not isinstance(a["decision_entry"], str) or not re.fullmatch(r"D\d{3}", a["decision_entry"]):
        out.append(f"{label}: decision_entry must be D followed by three digits")
    if not isinstance(a["statement"], str) or not a["statement"].strip():
        out.append(f"{label}: statement must be a non-empty string")
    entry = prc.read_entry_text(repo, a["decision_entry"]) if isinstance(a["decision_entry"], str) else None
    if entry is None:
        out.append(f"{label} names {a['decision_entry']}, which docs/DECISIONS.md does not hold")
    elif isinstance(a["pdf_sha256"], str) and isinstance(a["name"], str) and (a["pdf_sha256"] not in entry or a["name"] not in entry):
        out.append(
            f"{label}: entry {a['decision_entry']} does not contain both the person's name and the "
            f"PDF's SHA-256 {a['pdf_sha256']}; an attestation is the person's own statement in the decision log"
        )
    return out


def ledger_problems(repo: Path, ledger: dict[str, Any]) -> list[str]:  # noqa: C901, PLR0912
    """What makes a ledger unusable. The rules about people are the point of this function.

    An attestation is a small statement-shaped object, not a free-form note: exact keys,
    typed values, a real date, the candidate PDF's digest, distinct in-range pages, and exactly
    one matching read of kind `person`. These are shape controls only; they cannot establish
    that the named person read anything."""
    out: list[str] = []
    if ledger.get("schema") != LEDGER_SCHEMA:
        out.append(f"schema is {ledger.get('schema')!r}, not {LEDGER_SCHEMA!r}")
    decisions = (repo / "docs" / "DECISIONS.md").read_text() if (repo / "docs" / "DECISIONS.md").exists() else ""
    attested = ledger.get("reads_by_a_person", [])
    if not isinstance(attested, list):
        out.append("reads_by_a_person must be a list")
        attested = []
    candidate_pages = 0
    rc_path = repo / prc.RECORD
    if rc_path.exists():
        try:
            candidate_pages = int(json.loads(rc_path.read_text())["pdf"]["pages"])
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            out.append(f"{prc.RECORD} does not give the candidate PDF's page count")
    well_formed: dict[int, dict[str, Any]] = {}
    for i, a in enumerate(attested):
        label = f"reads_by_a_person[{i}]"
        before = len(out)
        out.extend(attestation_shape_problems(repo, a, label, candidate_pages))
        if isinstance(a, dict) and all(a.get(k) for k in ATTESTATION_KEYS):
            well_formed[i] = a
        elif len(out) == before:
            out.append(f"{label} must be an object holding every attestation key")
    seen = set()
    person_reads: list[dict[str, Any]] = []
    for r in ledger.get("reads", []):
        tag = r.get("entry", "?")
        if r.get("reader_kind") not in READER_KINDS:
            out.append(f"read {tag}: reader_kind must be one of {READER_KINDS}")
        if r.get("reader_kind") == "person":
            person_reads.append(r)
        if r.get("reader_kind") == "person" and not any(
            a.get("decision_entry") == tag and a.get("pdf_sha256") == r.get("pdf_sha256") for a in attested
        ):
            out.append(f"read {tag} is said to be a person's and reads_by_a_person holds no attestation of it")
        if tag in seen:
            out.append(f"read {tag} is listed twice")
        seen.add(tag)
        if decisions and not re.search(rf"^## {re.escape(tag)} ", decisions, re.M):
            out.append(f"read {tag}: no such entry in docs/DECISIONS.md")
        pages = r.get("pages_at_reading_size", [])
        digests = r.get("page_text_sha256", {})
        if not isinstance(pages, list) or any(not isinstance(p, int) or isinstance(p, bool) for p in pages):
            out.append(f"read {tag}: pages_at_reading_size must be a list of integer page numbers")
        elif len(set(pages)) != len(pages):
            out.append(f"read {tag}: pages_at_reading_size must not repeat a page")
        if not isinstance(digests, dict) or any(
            not re.fullmatch(r"\d+", str(p)) or not isinstance(d, str) or not re.fullmatch(r"[0-9a-f]{64}", d)
            for p, d in digests.items()
        ):
            out.append(f"read {tag}: page_text_sha256 must map page numbers to 64 lowercase hexadecimal digests")
        elif sorted(int(p) for p in digests) != sorted(pages):
            out.append(f"read {tag}: page_text_sha256 must hold exactly the pages in pages_at_reading_size")
    for i, a in well_formed.items():
        label = f"reads_by_a_person[{i}]"
        matches = [r for r in person_reads if r.get("entry") == a["decision_entry"]]
        if not matches:
            out.append(f"{label} has no matching read of kind 'person' in reads")
        elif len(matches) != 1:
            out.append(f"{label} has more than one matching read of kind 'person' in reads")
        else:
            read = matches[0]
            if read.get("pdf_sha256") != a["pdf_sha256"]:
                out.append(f"{label}: the matching read names another PDF SHA-256")
            if sorted(read.get("pages_at_reading_size", [])) != sorted(a["pages"]):
                out.append(f"{label}: the matching read's pages are not the attestation's pages")
    ids = [d.get("id") for d in ledger.get("defects", [])]
    if len(set(ids)) != len(ids):
        out.append("a defect id is listed twice")
    for d in ledger.get("defects", []):
        if d.get("question") not in QUESTION_KINDS:
            out.append(f"defect {d.get('id')}: question must be one of {QUESTION_KINDS}")
        if d.get("question") in MACHINE_KINDS and not d.get("check"):
            out.append(f"defect {d.get('id')}: a question a program can decide names its check")
        if d.get("decided_by") != "author":
            out.append(f"defect {d.get('id')}: whether a listed defect is corrected is the author's; decided_by must say so")
    listed = set(re.findall(r"^\| (L\d+) \|", (repo / "docs" / "PAPER-READ.md").read_text(), re.M))
    if listed - set(ids):
        out.append(f"docs/PAPER-READ.md lists {sorted(listed - set(ids), key=lambda s: int(s[1:]))}, which the ledger does not")
    return out


# ── machine checks of the tree ──────────────────────────────────────────────────────────────


def _first_cells(repo: Path, rel: str, wanted: tuple[str, ...]) -> list[str]:
    seen: list[str] = []
    for line in (repo / rel).read_text().splitlines():
        for w in wanted:
            if w in line.split("&")[0] + (line.split("&")[1] if "&" in line else "") and w not in seen:
                seen.append(w)
    return seen


def tree_check(repo: Path, check: dict[str, Any]) -> dict[str, Any]:
    """Run one check named by the ledger against the tree. `defect_still_there` is the defect's state."""
    kind = check["kind"]
    if kind == "phrase":
        text = re.sub(r"\s+", " ", (repo / check["file"]).read_text())
        return {DEFECT_KEY: check["phrase"] in text, "looked_for": check["phrase"], "in": check["file"]}
    if kind == "corpus_order":
        orders = {rel: _first_cells(repo, rel, ("Egocentric-10K", "EPIC-KITCHENS-100", "Ego4D")) for rel in check["files"]}
        return {DEFECT_KEY: len({tuple(v) for v in orders.values()}) > 1, "orders": orders}
    if kind == "first_row":
        rows = [ln.split("&")[0].strip() for ln in (repo / check["file"]).read_text().splitlines() if "&" in ln and "\\\\" in ln]
        ids = [r for r in rows if re.fullmatch(r"H\d+b?", r)]
        return {DEFECT_KEY: bool(ids) and ids[0] == check["id"], "first_rows": ids[:3], "in": check["file"]}
    if kind == "phrases_in_files":
        hits = {}
        for rel in check["files"]:
            text = (repo / rel).read_text() if (repo / rel).exists() else ""
            found = [p for p in check["phrases"] if re.search(p, text, re.I)]
            if found:
                hits[rel] = found
        return {DEFECT_KEY: bool(hits), "found": hits}
    raise CoverageError(f"unknown tree check {kind!r}")


def pdf_check(measured: dict[str, Any], check: dict[str, Any]) -> dict[str, Any]:
    """Read one answer out of the stored measurements of the candidate PDF."""
    kind = check["kind"]
    if kind == "running_header":
        pages = [r["page"] for r in measured["running_headers"] if r["header"] and not r["header_is_the_only_section_on_the_page"]]
        if "pages" in check:
            pages = [p for p in pages if p in check["pages"]]
        return {DEFECT_KEY: bool(pages), "pages_whose_header_is_not_the_only_section": pages}
    if kind == "header_over_other_content":
        rows = [r for r in measured["running_headers"] if r["page"] == check["page"]]
        caps = [f["item"] for f in measured["float_placement"] if f["caption_page"] == check["page"]]
        return {
            DEFECT_KEY: bool(rows) and rows[0]["header"] == check["header"] and check["item"] in caps,
            "header": rows[0]["header"] if rows else None,
            "captions_on_page": caps,
        }
    if kind == "page_fill":
        short = [r for r in measured["page_fill"] if r["share_of_text_block_filled"] < check["below"]]
        return {DEFECT_KEY: bool(short), "pages_filled_below": check["below"], "pages": short}
    if kind == "float_placement":
        rows = [f for f in measured["float_placement"] if f["item"] in check["items"]]
        return {DEFECT_KEY: None, "measured_only": True, "items": rows}
    raise CoverageError(f"unknown pdf check {kind!r}")


# ── the record ──────────────────────────────────────────────────────────────────────────────


def build(repo: Path, measured: dict[str, Any] | None) -> dict[str, Any]:
    ledger = _load(repo, LEDGER)
    problems = ledger_problems(repo, ledger)
    if problems:
        raise CoverageError("the ledger is refused:\n  " + "\n  ".join(problems))
    rc = _load(repo, prc.RECORD)
    now = {str(p["page"]): p["text_sha256"] for p in rc["inspection"]["pages"]}
    coverage = []
    for page in sorted(now, key=int):
        by = [
            {"entry": r["entry"], "reader_kind": r["reader_kind"], "candidate": r["candidate"][:7]}
            for r in ledger["reads"]
            if r["page_text_sha256"].get(page) == now[page]
        ]
        coverage.append(
            {
                "page": int(page),
                "read_at_reading_size_by": by,
                "by_a_program": any(b["reader_kind"] == "program" for b in by),
                "by_a_person": any(b["reader_kind"] == "person" for b in by),
            }
        )
    # reads of a build the record is not of: they count for no page here until a record is built
    # whose page prints the words that were read
    elsewhere = [
        {
            "entry": r["entry"],
            "reader_kind": r["reader_kind"],
            "build": r["candidate"][:7],
            "pages": [int(p) for p in r["page_text_sha256"] if r["page_text_sha256"][p] != now.get(p)],
        }
        for r in ledger["reads"]
        if r["candidate"] != rc["candidate"]["commit"]
    ]
    elsewhere = [e for e in elsewhere if e["pages"]]
    measured_is_of_record = measured is not None and measured["pdf_sha256"] == rc["pdf"]["sha256"]
    defects = []
    for d in ledger["defects"]:
        row = {k: d[k] for k in ("id", "question", "decided_by", "what")}
        row["a_program_can_decide_it"] = d["question"] in MACHINE_KINDS
        if d["question"] in ("source_phrase", "generated_order", "other_documents"):
            row["at_head"] = tree_check(repo, d["check"])
        elif d["question"] == "pdf_measure":
            row["on_the_measured_pdf"] = pdf_check(measured, d["check"]) if measured else None
        else:
            row["needs"] = d["needs"]
        if d.get("corrected_by"):
            row["corrected_by"] = d["corrected_by"]
        defects.append(row)
    return {
        "schema": SCHEMA,
        "candidate_record": {"commit": rc["candidate"]["commit"], "pdf_sha256": rc["pdf"]["sha256"], "pages": rc["pdf"]["pages"]},
        "summary": {
            "pages": len(coverage),
            "pages_read_at_reading_size_by_a_program": sum(c["by_a_program"] for c in coverage),
            "pages_read_at_reading_size_by_a_person": sum(c["by_a_person"] for c in coverage),
            "pages_with_no_read_at_reading_size": [c["page"] for c in coverage if not c["read_at_reading_size_by"]],
            "reads_by_a_person": len(ledger.get("reads_by_a_person", [])),
            "defects_listed": len(defects),
            "defects_a_program_can_decide": sum(d["a_program_can_decide_it"] for d in defects),
            "defects_that_need_a_person": [d["id"] for d in defects if not d["a_program_can_decide_it"]],
            "measurements_are_of_the_candidate_record": measured_is_of_record,
        },
        "coverage": coverage,
        "reads_of_words_the_record_does_not_hold": elsewhere,
        "defects": defects,
        "measured": measured,
    }


def stored_measurements(measured: dict[str, Any] | None) -> dict[str, Any] | None:
    """The stored measurements of the PDF with schema /1's `agree` under its present name.

    A measurement is of a PDF that `--render` does not have, so the stored one is kept and only
    the key is renamed; the reference, the pages and the boolean under it are not touched. A row
    that carries both names, or a /1 name with something other than a boolean, is refused.
    """
    if measured is None:
        return None
    out: dict[str, Any] = json.loads(json.dumps(measured))
    for row in out["back_references"]["rows"]:
        if "agree" in row:
            if NOTE_KEY in row or not isinstance(row["agree"], bool):
                raise CoverageError(f"reference {row.get('reference')}: a stored row holds `agree` and cannot be renamed")
            row[NOTE_KEY] = row.pop("agree")
    return out


def legacy_keys(obj: Any, at: str = "") -> list[str]:
    """Where the record still holds a key of schema /1, at any depth."""
    found: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            here = f"{at}.{key}" if at else key
            if key in LEGACY_KEYS:
                found.append(here)
            found.extend(legacy_keys(value, here))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(legacy_keys(value, f"{at}[{index}]"))
    return found


def _yn(v: Any) -> str:
    return {True: "yes", False: "no", None: "not decided"}[v]


def render(rec: dict[str, Any]) -> str:
    s, c = rec["summary"], rec["candidate_record"]
    m = rec["measured"]
    lines = [
        "# The paper's pages: who has read which, and what a program can decide",
        "",
        f"Generated by `scripts/paper_read_coverage.py` from `{LEDGER}`, `docs/PAPER-RC.json` and the",
        "tree; do not edit. `docs/PAPER-READ.md` holds the reads in prose. No number here is a result.",
        "",
        f"The candidate record is of commit `{c['commit']}`; its PDF has {c['pages']} pages and SHA-256",
        f"`{c['pdf_sha256']}`.",
        "",
        "## Reads",
        "",
        f"- Pages read at reading size by a program, with the words the record holds now: **{s['pages_read_at_reading_size_by_a_program']} of {s['pages']}**.",
        f"- Pages read at reading size by a person: **{s['pages_read_at_reading_size_by_a_person']} of {s['pages']}**.",
        "- Pages with no read at reading size: "
        + (", ".join(str(p) for p in s["pages_with_no_read_at_reading_size"]) or "none")
        + ".",
        "",
    ]
    if s["reads_by_a_person"] == 0:
        lines += [
            "**No person has read any page of this candidate, and nothing here says one has.** Every read",
            "listed is by a program of the kind that wrote most of the text. A program's read is not a",
            "substitute for the author's: it can find a wrong word and cannot say the paper is the one the",
            "authors mean to sign. How a person's read is recorded is in `docs/PAPER-READ.md`, \"A read by a",
            "person\"; this script never writes one.",
            "",
        ]
    lines += [
        "A read counts for a page only if the page text digest the read recorded equals the record's:",
        "the same words on the same page (`page_text_digest`; the footer stamp is left out).",
        "",
        "| Page | Read at reading size by |",
        "|---|---|",
    ]
    for row in rec["coverage"]:
        by = ", ".join(f"{b['entry']} ({b['reader_kind']}, on `{b['candidate']}`)" for b in row["read_at_reading_size_by"])
        lines.append(f"| {row['page']} | {by or '**nobody**'} |")
    for e in rec.get("reads_of_words_the_record_does_not_hold", []):
        if e["build"] == rec["candidate_record"]["commit"][:7]:
            continue
        lines += [
            "",
            f"{e['entry']} ({e['reader_kind']}) read page(s) {', '.join(map(str, e['pages']))} of the build at `{e['build']}`, "
            "which is not the record's and whose words on those pages the record does not hold. "
            "It counts for nothing above; it will count for a page of a later record that prints the same words.",
        ]
    lines += [
        "",
        "## The listed defects: which a program can decide",
        "",
        f"{s['defects_listed']} are listed. For {s['defects_a_program_can_decide']} the question is one a program can",
        "decide (is the sentence still in the source, is the float on that page); whether to correct any",
        "of them is the author's in every row. The others ("
        + ", ".join(s["defects_that_need_a_person"])
        + ") are questions of appearance or wording that need a person.",
        "",
        "| # | Question | A program can decide it | Still there | Evidence or what it needs |",
        "|---|---|---|---|---|",
    ]
    for d in rec["defects"]:
        if "at_head" in d:
            r = d["at_head"]
            ev = "; ".join(f"{k}: `{json.dumps(v, ensure_ascii=False)}`" for k, v in r.items() if k != DEFECT_KEY)
            there = _yn(r[DEFECT_KEY]) + " (tree at HEAD)"
        elif "on_the_measured_pdf" in d:
            r = d["on_the_measured_pdf"]
            if r is None:
                ev, there = "no measurement stored", "not decided"
            else:
                ev = "; ".join(f"{k}: `{json.dumps(v, ensure_ascii=False)}`" for k, v in r.items() if k not in (DEFECT_KEY, "measured_only"))
                there = ("measured, not judged" if r.get("measured_only") else _yn(r[DEFECT_KEY])) + " (measured PDF)"
        else:
            ev, there = d["needs"], "a person's question"
        if d.get("corrected_by"):
            ev = f"corrected by {d['corrected_by']}. " + ev
        lines.append(f"| {d['id']} | {d['what']} | {_yn(d['a_program_can_decide_it'])} | {there} | {ev} |")
    lines += ["", "## Machine checks of the PDF", ""]
    if m is None:
        lines += ["None stored.", ""]
    else:
        of = "the candidate record's" if s["measurements_are_of_the_candidate_record"] else "**not** the candidate record's: these are measurements of an earlier candidate"
        br, tc = m["back_references"], m["table_cells"]
        lines += [
            f"Measured on the PDF with SHA-256 `{m['pdf_sha256']}` (candidate `{m['candidate'][:7]}`, {m['poppler']}),",
            f"which is {of}.",
            "",
            f"- **Reference notes.** {br['notes_that_agree']} of {br['references']} \"(Cited on p.)\" notes name exactly the pages whose text cites the reference."
            + "".join(
                f" Reference {r['reference']}: the note names {r['note_names_pages']}, the text cites it on {r['pages_citing_it']}."
                for r in br["rows"]
                if not r[NOTE_KEY]
            ),
            f"- **Tables 12 and 14, cell against cell.** {tc['comparisons_that_hold']} of {tc['comparisons']} comparisons hold over {tc['table_12_rows']} rows of Table 12 and {tc['table_14_rows']} of Table 14:"
            " each net is the difference of its two counts over n, each p is the exact two-sided McNemar value of its two counts,"
            " each confusion matrix sums to its n, the per-corpus discordant counts of Table 12 are Table 14's off-diagonal cells,"
            " and the corpora and the batches each sum to the pooled row. This holds the printed cells to each other, not to a result file.",
            "- **Running header.** Pages whose header is not the only section on the page: "
            + (", ".join(str(r["page"]) for r in m["running_headers"] if r["header"] and not r["header_is_the_only_section_on_the_page"]) or "none")
            + ".",
            "- **How full each page is** (share of the text block's height reached by the lowest word above the footer): "
            + ", ".join(f"{r['page']}: {r['share_of_text_block_filled']:.2f}" for r in m["page_fill"])
            + ".",
            "- **Floats of the main text set on a page other than the one that first refers to them**: "
            + (
                "; ".join(
                    f"{f['item']} (caption on {f['caption_page']}, first reference on {f['first_reference_page']})"
                    for f in m["float_placement"]
                    if f["in_main_text"] and f["pages_after_first_reference"] not in (0, None)
                )
                or "none"
            )
            + ". Floats on the page of their first reference may still stand above it; that is not measured.",
            "",
        ]
    lines += [
        "## What none of this is",
        "",
        "A machine check is not a read and a program's read is not a person's. Nothing here checks a",
        "number against its result file (`make check-prose-figures` does), a reference against its",
        "source, or whether any sentence should be in the paper.",
        "",
    ]
    return "\n".join(lines)


def write(repo: Path, rec: dict[str, Any]) -> None:
    text = json.dumps(rec, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    (repo / RECORD).write_text(text)
    (repo / RENDERED).write_text(render(json.loads(text)))  # the rendering of the file as stored, key order included


def check(repo: Path) -> dict[str, Any]:
    stored = _load(repo, RECORD)
    old = legacy_keys(stored)
    fresh = build(repo, stored_measurements(stored.get("measured")))
    if old:  # a /1 record is not rendered: the page is written from the present names
        problem = f"{RECORD} holds a key of schema /1 ({', '.join(old[:3])}{' ...' if len(old) > 3 else ''}); run `make paper-read-coverage`"
        return {"problems": [problem], "summary": fresh["summary"]}
    problems = []
    if fresh != stored:
        keys = sorted(k for k in set(fresh) | set(stored) if fresh.get(k) != stored.get(k))
        problems.append(f"{RECORD} is not what the ledger, the candidate record and the tree give now (differs in: {', '.join(keys)}); run `make paper-read-coverage`")
    if (repo / RENDERED).read_text() != render(stored):
        problems.append(f"{RENDERED} is not the rendering of {RECORD}")
    return {"problems": problems, "summary": fresh["summary"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--measure", metavar="PDF", type=Path)
    g.add_argument("--render", action="store_true")
    g.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.check:
            res = check(_ROOT)
            for p in res["problems"]:
                print(f"FAIL: {p}", file=sys.stderr)
            s = res["summary"]
            print(
                f"paper read coverage: {s['pages_read_at_reading_size_by_a_program']} of {s['pages']} pages read at reading size by a program, "
                f"{s['pages_read_at_reading_size_by_a_person']} by a person; measurements "
                + ("are" if s["measurements_are_of_the_candidate_record"] else "are NOT")
                + " of the candidate record"
            )
            return 1 if res["problems"] else 0
        measured = measure(_ROOT, args.measure) if args.measure else stored_measurements(_load(_ROOT, RECORD).get("measured"))
        rec = build(_ROOT, measured)
        write(_ROOT, rec)
        print(json.dumps(rec["summary"], indent=2))
        return 0
    except CoverageError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
