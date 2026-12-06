"""The candidate record, the page-read account and the ledger, held to each other (D202).

    python3 scripts/paper_rc_reconcile.py           # offline: write docs/PAPER-RC-RECONCILE.{json,md}
    python3 scripts/paper_rc_reconcile.py --check   # offline: both files are what the committed records give, and nothing disagrees
    python3 scripts/paper_rc_reconcile.py --accounts [--close]   # offline, writes nothing: the four gates of the page accounts as one

Three files answer "who has read which page", each of something else: `docs/PAPER-RC.json` is
of one commit and may be of an older paper; `docs/PAPER-READ-COVERAGE.json` (D183) counts reads
of that record's pages; `docs/PAPER-READ-DEBT.json` (D195) counts reads of the paper in the
tree. After a merge edits the paper the first two are of an older paper and say "26 of 26 read
by a program" while the third may name pages nobody has read. Each is right about its own
subject, and nothing compared them. This does, from committed files only, and answers the one
question a rebuild needs answered first: if `make paper-rc` ran on the paper in the tree now,
which pages of the new record would have a program's read behind them.

It keeps a program's reads and a person's apart everywhere and never adds them. A person's
read exists only as an attestation in `reads_by_a_person` of the ledger, which no program
writes. With none there, `wording_problems` refuses, in the generated pages and in the help
lines of the paper targets, a sentence that speaks of a read by a person, by an author or by
eye without saying in the same sentence that there is none or that it is a condition, and
requires each generated page to carry its sentence that says so.

`--accounts` is the one gate `make validate` and the close order ask (`make
check-paper-read-accounts`, `scripts/close_chain.py` record `paper-read-accounts`): the handoff's
statement about the candidate record, the two page accounts and this record, each by its own
check, with one line that gives a program's reads and a person's as two counts. A stale candidate
record passes when every file calls it stale; it is a rebuild that is owed, not a wrong file. In
a clone without the candidate commit nothing can be compared: without `--close` that is said
and passes (as `make check-paper-rc-status` does), with `--close` it is refused, because a
close is not made on a comparison that did not run.

Builds, measures, tags and uploads nothing; reads no PDF. The record holds no boolean and no
value in it is a result. Not a candidate record: `make paper-rc` writes that, at a head.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import paper_read_coverage as cov  # noqa: E402
import paper_read_debt as debt  # noqa: E402
import paper_release_candidate as prc  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier-paper-rc-reconcile/1"
RECORD = "docs/PAPER-RC-RECONCILE.json"
RENDERED = "docs/PAPER-RC-RECONCILE.md"
CURRENT, STALE, UNKNOWN = "current", "stale", "not comparable in this clone"
NO_PERSON = "No person has read any page"
# each generated page and the sentence it must carry while the ledger holds no attestation
MUST_SAY = {
    prc.RENDERED: prc.READ_KIND_SENTENCES[0],
    cov.RENDERED: NO_PERSON,
    debt.RENDERED: NO_PERSON,
    RENDERED: NO_PERSON,
}
# a read that is not a program's, spoken of
_WHO = r"(?:person|people|author|authors|human|humans|owner|maintainer|reviewer|co-?author|co-?authors)"
_PERSON_READ = re.compile(
    r"\bby eye\b|\bby hand\b|\bproof-?read|\beyeball\w*|\bmanual(?:ly)?[- ](?:read|reviewed|checked|review|check|inspection|inspected)\b"
    r"|\bvisual(?:ly)?[- ](?:read|reviewed|checked|review|check|inspection|inspected)\b"
    rf"|\b{_WHO}(?:'s)?[- ](?:read|reviewed|checked|verified|approved|signed)\b"
    rf"|\b(?:read|reviewed|checked|verified|approved|signed(?: off)?|looked over|gone through|inspected)(?: at reading size)? by (?:a|the|an|its|their|one|each|every|all|both)? ?{_WHO}\b"
    rf"|\b(?:a|the|one|every|each|its|their) {_WHO}(?:'s| has| have| had)? (?:read|reviewed|checked|signed off|looked over|went through)\b"
    rf"|\b{_WHO} (?:have |has |had )?(?:read|reviewed|signed off on|looked over|went through)\b"
    r"|\bsign(?:ed)?[- ]off\b",
    re.I,
)
# the double negative: "pages no person has read: 0" says a person has read every page
_NONE_UNREAD = re.compile(
    rf"\b(?:no|not (?:yet )?read by (?:a|any)|unread by (?:a|any)) {_WHO}\b[^.]*?(?:\*\*0 of \d+\*\*|: 0\b|: \*\*0\*\*|: none\b|\bzero\b)",
    re.I,
)
# what makes such a sentence a denial, a condition, or the rule for adding one. It counts only
# before the words that speak of the read: "The author has read every page and found no defect"
# denies a defect, not the read.
_DENIES_BEFORE = re.compile(
    r"\b(?:no|not|none|never|nobody|nothing|cannot|only|when|if|unless|until|whether|without|refus\w+|how|neither|nor)\b",
    re.I,
)
# after them, only a count of none or the rule that such a read is an attestation
_DENIES_AFTER = re.compile(
    r"\*\*0 of \d+\*\*|: 0\b|\b0 by a person\b|\benters the ledger only as\b|\bis (?:not|no)\b|\bdoes not\b|\bexists only as\b",
    re.I,
)
# a count of pages read with no reader named: "27 of 27 pages have been read" lets a program's
# read pass for anyone's
_UNNAMED_READ = re.compile(
    r"\b(?:pages?|paper|candidate|pdf)\b[^.|]*?\b(?:has|have|had|was|were|is|are)(?: all| each| now| fully| already)? (?:been )?read\b(?! (?:at reading size )?by\b)"
    r"|\b(?:fully|completely|entirely) read\b",
    re.I,
)
_NAMES_A_PROGRAM = re.compile(r"\bprogram(?:'s)?\b", re.I)
CLOSE_PAGE = "docs/CLOSE-CHAIN.md"  # the close order names the page accounts as a record; what it says of them is scanned too
NOT_COMPARED = "the candidate commit is not in this clone; the page accounts were not compared"
_HELP_TARGETS = re.compile(r"^(paper-rc[\w-]*|check-paper-rc[\w-]*|paper-read-[\w-]*|check-paper-read-[\w-]*):.*?## (.*)$", re.M)


class ReconcileError(RuntimeError):
    pass


def sentences(text: str) -> list[str]:
    """Sentences of a Markdown page, a table row or a list item being one each. A heading and
    a table's header row label what stands under them and claim nothing, so they are left out."""
    out: list[str] = []
    rows = text.split("\n")
    text = "\n".join(
        ln for i, ln in enumerate(rows)
        if not ln.lstrip().startswith("#") and not (i + 1 < len(rows) and re.fullmatch(r"\s*\|(?:\s*:?-+:?\s*\|)+\s*", rows[i + 1]))
    )
    for block in re.split(r"\n\s*\n|\n(?=\s*[-|#])|(?<=\|)\n", text):
        flat = " ".join(block.split())
        out += [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z`*\"(])", flat) if s]
    return out


def _person_read_match(sentence: str) -> re.Match[str] | None:
    """The first person-read wording that is prose, not a fragment of a hyphenated artifact name.

    `docs/PAPER-PERSON-READ-OWNER-PACKET.json` is a file name, not a claim that a person read the
    paper. It still contains the literal hyphenated fragment the broad wording scan looks for. A
    fragment embedded between two more hyphens is therefore not a prose match; a person-read claim
    in ordinary words still is.
    """
    for match in _PERSON_READ.finditer(sentence):
        before = sentence[match.start() - 1] if match.start() else ""
        after = sentence[match.end()] if match.end() < len(sentence) else ""
        if before == "-" and after == "-":
            continue
        return match
    return None


def is_conflation(sentence: str) -> bool:
    """One sentence speaks of a read that is not a program's, or of a read with no reader named,
    and nothing before those words denies it or makes it a condition. A heuristic over words:
    `tests/test_paper_read_accounts.py` lists the sentences it is known not to see."""
    if _NONE_UNREAD.search(sentence):
        return True
    m = _person_read_match(sentence)
    cut = m.start() if m else 0
    if m is None:
        m = _UNNAMED_READ.search(sentence)
        if m is None or _NAMES_A_PROGRAM.search(sentence):
            return False
        cut = m.end()  # the match runs from the thing read to the verb; a condition between them counts
    return not (_DENIES_BEFORE.search(sentence[:cut]) or _DENIES_AFTER.search(sentence[cut:]))


def conflations(text: str) -> list[str]:
    """Sentences that speak of a person's read and do not deny it or make it a condition."""
    return [s for s in sentences(text) if is_conflation(s)]


def scanned_texts(repo: Path) -> dict[str, str]:
    texts = {rel: (repo / rel).read_text() for rel in MUST_SAY if (repo / rel).exists()}
    handoff = (repo / prc.HANDOFF).read_text() if (repo / prc.HANDOFF).exists() else ""
    if handoff.count(prc.STATUS_BEGIN) == 1 and handoff.count(prc.STATUS_END) == 1:
        texts[f"{prc.HANDOFF} (the generated status block)"] = prc._split_handoff(handoff)[1]
    if (repo / CLOSE_PAGE).exists():
        texts[CLOSE_PAGE] = (repo / CLOSE_PAGE).read_text()
    makefile = (repo / "Makefile").read_text() if (repo / "Makefile").exists() else ""
    for m in _HELP_TARGETS.finditer(makefile):
        texts[f"Makefile ({m.group(1)})"] = m.group(2)
    return texts


def wording_problems(repo: Path, attestations: int) -> list[str]:
    """Empty when a person's read is attested: then the ledger's own rules decide what may be said."""
    if attestations:
        return []
    out: list[str] = []
    texts = scanned_texts(repo)
    for rel, text in texts.items():
        out += [f"{rel}: speaks of a read that is not a program's while the ledger attests none: {s[:160]!r}" for s in conflations(text)]
    for rel, must in MUST_SAY.items():
        if rel in texts and must not in texts[rel]:
            out.append(f"{rel}: does not carry the sentence {must!r}")
    return out


def _by(rows: list[dict[str, Any]], kind: str, key: str) -> list[int]:
    return [r["page"] for r in rows if any(b["reader_kind"] == kind for b in r[key])]


def build(repo: Path) -> dict[str, Any]:
    ledger, rc = cov._load(repo, cov.LEDGER), cov._load(repo, prc.RECORD)
    stored_debt, stored_cov = cov._load(repo, debt.RECORD), cov._load(repo, cov.RECORD)
    problems = cov.ledger_problems(repo, ledger)
    if problems:
        raise ReconcileError("the ledger is refused:\n  " + "\n  ".join(problems))
    attestations = len(ledger.get("reads_by_a_person", []))
    changed = prc.changed_since(repo, rc["candidate"]["commit"])
    state = UNKNOWN if changed is None else (STALE if changed else CURRENT)

    # the record's pages, counted again here from the ledger and not taken from the coverage file
    record_digests = {int(p["page"]): p["text_sha256"] for p in rc["inspection"]["pages"]}
    record_rows = [
        {"page": n, "by": [{"reader_kind": r["reader_kind"]} for r in ledger["reads"] if r["page_text_sha256"].get(str(n)) == d]}
        for n, d in sorted(record_digests.items())
    ]
    tree = debt.build(repo, stored_debt["measured"])
    tree_rows = tree["pages"]
    tree_pages = [r["page"] for r in tree_rows]
    of_tree = tree["measurement_is"] == debt.OF_THE_TREE

    def side(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
        pages = [r["page"] for r in rows]
        prog, pers = _by(rows, "program", key), _by(rows, "person", key)
        return {
            "pages": len(pages),
            "a_program": {"read": prog, "not_read": [p for p in pages if p not in prog]},
            "a_person": {"read": pers, "not_read": [p for p in pages if p not in pers]},
        }

    record_side, tree_side = side(record_rows, "by"), side(tree_rows, "read_at_reading_size_by")
    disagreements: list[str] = []
    want = {"commit": rc["candidate"]["commit"], "pdf_sha256": rc["pdf"]["sha256"], "pages": rc["pdf"]["pages"]}
    for rel, got in ((debt.RECORD, stored_debt.get("candidate_record", {})), (cov.RECORD, stored_cov.get("candidate_record", {}))):
        diff = [k for k in want if k in got and got[k] != want[k]] + [k for k in ("commit",) if k not in got]
        if diff:
            disagreements.append(f"{rel} names a candidate record that is not {prc.RECORD}'s ({', '.join(diff)} differ); rerender it")
    if stored_debt != tree:
        disagreements.append(f"{debt.RECORD} is not what the ledger and the record give now; run `make paper-read-debt`")
    s = stored_cov.get("summary", {})
    if s.get("pages_read_at_reading_size_by_a_program") != len(record_side["a_program"]["read"]) or s.get(
        "pages_read_at_reading_size_by_a_person"
    ) != len(record_side["a_person"]["read"]):
        disagreements.append(f"{cov.RECORD} does not count the record's pages as the ledger gives them now; run `make paper-read-coverage`")
    if not attestations and (record_side["a_person"]["read"] or tree_side["a_person"]["read"] or s.get("reads_by_a_person")):
        disagreements.append("a page is counted as read by a person and the ledger holds no attestation")
    if state == CURRENT and of_tree:
        if tree["summary"]["pages_whose_words_are_not_the_candidate_records"]:
            disagreements.append("the record is current and the account of the tree's paper names pages that are not the record's; measure again")
        if tree_side != record_side:
            disagreements.append("the record is current and the two page accounts differ; rerender both")
    if state == STALE and not of_tree:
        pass  # both are of older papers and both say so; nothing can be compared

    if of_tree:
        unread = tree_side["a_program"]["not_read"]
        rebuilt: dict[str, Any] = {
            "said_of": f"the paper `make paper-source` built at {tree['measured']['built_at'][:12]}, whose files are the tree's",
            "pages": len(tree_pages),
            "pages_whose_words_the_current_record_does_not_hold": tree["summary"]["pages_whose_words_are_not_the_candidate_records"],
            "pages_a_program_has_read": tree_side["a_program"]["read"],
            "pages_a_program_would_have_to_read_first": unread,
            "program_side": (
                "every page of a record rebuilt now would have a program's read of the same words behind it"
                if not unread else f"{len(unread)} page(s) of a record rebuilt now would have no read behind them"
            ),
            "person_side": (
                "no person has read any page, and a rebuild does not change that"
                if not tree_side["a_person"]["read"] else "pages a person has read are listed; the others have a program's read at most"
            ),
        }
    else:
        rebuilt = {
            "said_of": "nothing: the page account was measured on an earlier paper",
            "program_side": "unknown until `make paper-source` and `make paper-read-debt MEASURE=1` are run on the tree's paper",
            "person_side": "no person has read any page, and a rebuild does not change that" if not attestations else "see the ledger",
        }
    return {
        "schema": SCHEMA,
        "what": (
            "The candidate record, the two page-read accounts and the ledger compared, from committed files. "
            "A program's reads and a person's are separate lists and are never added. Not a candidate record and not a result."
        ),
        "candidate_record": {**want, "state": state, "paper_files_changed_since": changed or []},
        "page_account_of_the_tree": {
            "measurement_is": tree["measurement_is"], "built_at": tree["measured"]["built_at"],
            "pdf_sha256": tree["measured"]["pdf_sha256"], "pages": tree["measured"]["pages"],
        },
        "attestations_by_a_person_in_the_ledger": attestations,
        "reads_of_the_candidate_records_pages": record_side,
        "reads_of_the_pages_of_the_measured_paper": tree_side,
        "if_the_record_were_rebuilt_now": rebuilt,
        "disagreements": disagreements,
    }


def render(rec: dict[str, Any]) -> str:
    c, t, r = rec["candidate_record"], rec["page_account_of_the_tree"], rec["if_the_record_were_rebuilt_now"]
    rs, ts = rec["reads_of_the_candidate_records_pages"], rec["reads_of_the_pages_of_the_measured_paper"]
    rng = debt._ranges

    def row(name: str, s: dict[str, Any]) -> str:
        return (
            f"| {name} | {s['pages']} | {len(s['a_program']['read'])} ({rng(s['a_program']['read'])}) | {rng(s['a_program']['not_read'])} "
            f"| {len(s['a_person']['read'])} ({rng(s['a_person']['read'])}) | {rng(s['a_person']['not_read'])} |"
        )

    lines = [
        "# The candidate record and the paper in the tree: the page reads, reconciled",
        "",
        f"Generated by `scripts/paper_rc_reconcile.py` from `{prc.RECORD}`, `{cov.LEDGER}`, `{cov.RECORD}` and",
        f"`{debt.RECORD}`; do not edit. Offline: no PDF is read and nothing is built. No number here is a result.",
        "",
        f"The candidate record is of `{c['commit'][:12]}` ({c['pages']} pages). **It is {c['state']}.**"
        + (" Changed since: " + ", ".join(f"`{f}`" for f in c["paper_files_changed_since"]) + "." if c["paper_files_changed_since"] else ""),
        f"The page account is {t['measurement_is']}: the build at `{t['built_at'][:12]}`, {t['pages']} pages,",
        f"PDF SHA-256 `{t['pdf_sha256']}`.",
        "",
        "## The reads, a program's and a person's apart",
        "",
        "The two kinds of reader are separate columns and are not added together. A program's read",
        "takes nothing off a person's column.",
        "",
        "| Pages of | Pages | Read by a program | Not read by a program | Read by a person | Not read by a person |",
        "|---|---|---|---|---|---|",
        row("the candidate record", rs),
        row("the measured paper", ts),
        "",
    ]
    if not rec["attestations_by_a_person_in_the_ledger"]:
        lines += [
            f"**{NO_PERSON} of either, and no count of a program's reads above says otherwise.** The ledger",
            "holds 0 attestations (`docs/PAPER-READ.md`, \"A read by a person\"); no program writes one. A program's",
            "read is by a program of the kind that wrote most of the text.",
            "",
        ]
    lines += [
        "## If `make paper-rc` were run now",
        "",
        f"Said of: {r['said_of']}.",
        "",
        f"- A program's side: {r['program_side']}.",
    ]
    if "pages" in r:
        lines += [
            f"  Pages a program would have to read first: {rng(r['pages_a_program_would_have_to_read_first'])}.",
            f"  Pages whose words the current record does not hold under that number: {rng(r['pages_whose_words_the_current_record_does_not_hold'])}.",
        ]
    lines += [
        f"- A person's side: {r['person_side']}.",
        "",
        "This is a statement about text digests, not about a head. The rebuild itself is of one commit",
        "and is the integration's: the runbook in `docs/PAPER-READ.md`. A page digest is of extracted",
        "text and does not see a figure redrawn with the same words in it.",
        "",
        "## Disagreements between the records",
        "",
    ]
    lines += [f"- {d}" for d in rec["disagreements"]] or ["None."]
    lines += [
        "",
        "A stale record is not a disagreement: the record counts reads of its own pages, the account",
        "counts reads of the tree's, and the two tables above may differ for that reason alone.",
        "",
    ]
    return "\n".join(lines)


def write(repo: Path, rec: dict[str, Any]) -> None:
    text = json.dumps(rec, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    (repo / RECORD).write_text(text)
    (repo / RENDERED).write_text(render(json.loads(text)))


def check(repo: Path) -> dict[str, Any]:
    fresh = build(repo)
    problems = list(fresh["disagreements"])
    if not (repo / RECORD).exists() or json.loads((repo / RECORD).read_text()) != fresh:
        problems.append(f"{RECORD} is not what the committed records give now; run `make paper-rc-reconcile` (offline)")
    elif not (repo / RENDERED).exists() or (repo / RENDERED).read_text() != render(fresh):
        problems.append(f"{RENDERED} is not the rendering of {RECORD}")
    if debt.no_boolean(fresh):
        problems.append(f"{RECORD} holds a boolean at {', '.join(debt.no_boolean(fresh)[:3])}")
    problems += wording_problems(repo, fresh["attestations_by_a_person_in_the_ledger"])
    return {"problems": problems, "record": fresh}


def accounts_line(rec: dict[str, Any]) -> str:
    """One line for a gate's output. A program's reads and a person's are two counts of each
    paper and are never added; a count of none by a person is printed as that."""
    c, t = rec["candidate_record"], rec["page_account_of_the_tree"]
    rs, ts = rec["reads_of_the_candidate_records_pages"], rec["reads_of_the_pages_of_the_measured_paper"]

    def side(s: dict[str, Any]) -> str:
        return f"{s['pages']} pages, a program has read {len(s['a_program']['read'])}, a person {len(s['a_person']['read'])}"

    return f"paper read accounts: candidate record {c['commit'][:12]} {c['state']}: {side(rs)}; page account {t['measurement_is']}: {side(ts)}"


def accounts(repo: Path, close: bool = False) -> dict[str, Any]:
    """The four gates of the page accounts as one answer, offline, writing nothing: the handoff's
    statement about the candidate record, the coverage of the record's pages, the debt of the
    tree's pages, and the reconciliation with its wording rules. `compared` is a word, not a
    boolean a reader could take for a verdict on the paper."""
    if prc.status_block(repo) is None:
        return {"compared": "no", "problems": [NOT_COMPARED + "; a close is not made on that"] if close else [], "line": NOT_COMPARED}
    problems: list[str] = []
    try:
        prc.check_status(repo)
    except prc.CandidateError as e:
        problems.append(f"make check-paper-rc-status: {str(e).splitlines()[0]}")
    for name, run in (("make check-paper-read-coverage", cov.check), ("make check-paper-read-debt", debt.check)):
        try:
            problems += [f"{name}: {p}" for p in run(repo)["problems"]]
        except (cov.CoverageError, debt.DebtError, prc.CandidateError, KeyError) as e:
            problems.append(f"{name}: refused: {e}")
    res = check(repo)
    problems += [f"make check-paper-rc-reconcile: {p}" for p in res["problems"]]
    return {"compared": "yes", "problems": problems, "line": accounts_line(res["record"])}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="offline; write nothing")
    ap.add_argument("--accounts", action="store_true", help="offline; write nothing: the candidate status, both page accounts and the reconciliation")
    ap.add_argument("--close", action="store_true", help="with --accounts: refuse a clone in which nothing could be compared")
    args = ap.parse_args(argv)
    try:
        if args.accounts:
            got = accounts(_ROOT, close=args.close)
            for p in got["problems"]:
                print(f"FAIL: {p}", file=sys.stderr)
            print(got["line"])
            return 1 if got["problems"] else 0
        if args.check:
            res = check(_ROOT)
            for p in res["problems"]:
                print(f"FAIL: {p}", file=sys.stderr)
            rec = res["record"]
        else:
            rec = build(_ROOT)
            write(_ROOT, rec)
        r = rec["if_the_record_were_rebuilt_now"]
        print(f"candidate record {rec['candidate_record']['state']}; a program's side: {r['program_side']}; a person's side: {r['person_side']}")
        return 1 if args.check and res["problems"] else 0
    except (ReconcileError, debt.DebtError, cov.CoverageError, prc.CandidateError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
