"""The owner's executable packet for the paper read no person has yet made.

    python3 scripts/paper_person_read_owner_packet.py --write                  # offline: write docs/PAPER-PERSON-READ-OWNER-PACKET.{json,md}
    python3 scripts/paper_person_read_owner_packet.py --check                  # offline: both files are what committed inputs give, controls refused
    python3 scripts/paper_person_read_owner_packet.py --format-attestation F   # offline: validate F and print the two ledger objects
    python3 scripts/paper_person_read_owner_packet.py --schema                 # print the executable attestation schema

The packet answers verifier N4 without pretending the debt away. It binds the owner to the
candidate record's PDF and page digests, accounts for every page with a program's reads and a
person's reads in separate columns, states the attestation schema as executable rules, and
runs negative controls in memory against the ledger gate. Its rollback plan is a reversal
commit, never a rewrite of the decision log.

Nothing here reads a page, writes `docs/PAPER-READ-LEDGER.json`, or decides that an
attestation is true. `--format-attestation` is a formatting and consistency check for a file
the named person has written after that person's own read; it refuses placeholders, a stale
candidate, a digest mismatch, a missing page, and a decision entry that does not contain the
same name and PDF SHA-256. It prints JSON for the owner to paste. The printed objects are not
evidence: the person's decision entry is the evidence, and the committer remains responsible
for it. No human read is simulated here or in the tests.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))

import paper_rc_reconcile as reconcile  # noqa: E402
import paper_read_coverage as cov  # noqa: E402
import paper_read_debt as debt  # noqa: E402
import paper_release_candidate as prc  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier-paper-person-read-owner-packet/1"
ATTESTATION_SCHEMA = "vernier-paper-person-read-attestation/1"
RECORD = "docs/PAPER-PERSON-READ-OWNER-PACKET.json"
RENDERED = "docs/PAPER-PERSON-READ-OWNER-PACKET.md"
NO_PERSON = "No person has read any page"
PROTECTED_PATHS = (
    "docs/PRE-REGISTRATION.md",
    "docs/PREREG-V2.md",
    "docs/RUBRIC.md",
    "data/membership/",
    "data/labels/",
)


class PacketError(RuntimeError):
    pass


def _load(repo: Path, rel: str) -> dict[str, Any]:
    out: dict[str, Any] = json.loads((repo / rel).read_text())
    return out


def _write_json(repo: Path, rel: str, obj: dict[str, Any]) -> None:
    (repo / rel).write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def _is_sha256(text: Any) -> bool:
    return isinstance(text, str) and len(text) == 64 and all(c in "0123456789abcdef" for c in text)


def _valid_pages(pages: Any) -> bool:
    return (
        isinstance(pages, list)
        and bool(pages)
        and all(isinstance(p, int) and not isinstance(p, bool) for p in pages)
        and len(set(pages)) == len(pages)
    )


def validate_attestation(repo: Path, attestation: Any, *, require_all_pages: bool = True) -> list[str]:
    """Problems with a prospective attestation, beyond the ledger schema shared with D183.

    The additional owner-packet rules are operational: the candidate record must be current,
    the digest must be that record's, the full read this packet exists for must cover every
    page unless partial coverage is explicitly allowed, and the entry must not already be used.
    """
    rc = _load(repo, prc.RECORD)
    recon = _load(repo, reconcile.RECORD)
    ledger = _load(repo, cov.LEDGER)
    pages_in_pdf = int(rc["pdf"]["pages"])
    problems = cov.attestation_shape_problems(repo, attestation, "attestation", pages_in_pdf)
    if not isinstance(attestation, dict):
        return problems
    if recon["candidate_record"]["state"] != reconcile.CURRENT:
        problems.append(
            f"attestation: the candidate record is {recon['candidate_record']['state']}; do not attest the old PDF, rebuild the record first"
        )
    digest = attestation.get("pdf_sha256")
    if _is_sha256(digest) and digest != rc["pdf"]["sha256"]:
        problems.append(f"attestation: pdf_sha256 is not the candidate record's {rc['pdf']['sha256']}")
    pages = attestation.get("pages")
    if _valid_pages(pages):
        page_list = cast(list[int], pages)
        if all(1 <= p <= pages_in_pdf for p in page_list) and require_all_pages and sorted(page_list) != list(range(1, pages_in_pdf + 1)):
            missing = sorted(set(range(1, pages_in_pdf + 1)) - set(page_list))
            problems.append(f"attestation: this packet is for the full read; pages missing: {missing}")
    entry = attestation.get("decision_entry")
    if isinstance(entry, str):
        if any(a.get("decision_entry") == entry for a in ledger.get("reads_by_a_person", [])):
            problems.append(f"attestation: reads_by_a_person already uses {entry}")
        if any(r.get("entry") == entry for r in ledger.get("reads", [])):
            problems.append(f"attestation: reads already uses {entry}")
    return problems


def insertion_objects(repo: Path, attestation: dict[str, Any], *, require_all_pages: bool = True) -> dict[str, Any]:
    """The two JSON elements a valid prospective attestation implies. Nothing is written."""
    problems = validate_attestation(repo, attestation, require_all_pages=require_all_pages)
    if problems:
        raise PacketError("; ".join(problems))
    rc = _load(repo, prc.RECORD)
    digests = {int(row["page"]): str(row["text_sha256"]) for row in rc["inspection"]["pages"]}
    pages = sorted(attestation["pages"])
    ordered_attestation = {key: attestation[key] for key in cov.ATTESTATION_KEYS}
    read = {
        "entry": attestation["decision_entry"],
        "candidate": rc["candidate"]["commit"],
        "pdf_sha256": attestation["pdf_sha256"],
        "reader_kind": "person",
        "pages_at_reading_size": pages,
        "how": "the person's own attestation; the decision entry states the read and what it found",
        "page_text_sha256": {str(page): digests[page] for page in pages},
        "note": "Formatted from the person's attestation by scripts/paper_person_read_owner_packet.py; formatting is not evidence.",
    }
    return {
        "reads_by_a_person_element": ordered_attestation,
        "reads_element": read,
        "warning": "Paste both elements together in one commit. This output checks shape and consistency only; it does not establish that a read occurred.",
    }


def attestation_schema(pages_in_pdf: int) -> dict[str, Any]:
    return {
        "schema": ATTESTATION_SCHEMA,
        "exact_keys": list(cov.ATTESTATION_KEYS),
        "additional_keys": "refused",
        "types": {
            "name": "non-empty string naming the reader",
            "date": "YYYY-MM-DD and a real calendar date",
            "pdf_sha256": "64 lowercase hexadecimal characters",
            "pages": f"non-empty list of distinct integers, each a page from 1 to {pages_in_pdf}",
            "decision_entry": "D followed by three digits",
            "statement": "non-empty string written by the reader",
        },
        "provenance_rules": [
            "docs/DECISIONS.md holds the decision entry",
            "that entry contains the same reader name and the same full PDF SHA-256",
            "exactly one reads element of kind person matches the attestation",
            "the matching read names the same PDF SHA-256 and exactly the same pages",
        ],
        "owner_packet_rules": [
            "the candidate record is current",
            "pdf_sha256 equals the candidate record's pdf.sha256",
            "the formatting command requires every page unless --allow-partial is explicit",
            "the decision entry is not already used in reads or reads_by_a_person",
        ],
        "passing_means": "shape and internal consistency only; never that the named person read anything",
    }


def _base_attestation(rc: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": "Negative Control Example",
        "date": "2026-01-01",
        "pdf_sha256": rc["pdf"]["sha256"],
        "pages": [1],
        "decision_entry": str(rc.get("page_read_entry") or "D001"),
        "statement": "negative control only; not an attestation",
    }


def _control(
    repo: Path,
    ledger: dict[str, Any],
    case: str,
    mutate: Callable[[dict[str, Any]], None],
    expected: tuple[str, ...],
) -> dict[str, Any]:
    changed = copy.deepcopy(ledger)
    mutate(changed)
    problems = cov.ledger_problems(repo, changed)
    matched = [p for p in problems if any(text in p for text in expected)]
    return {
        "case": case,
        "expected": "refused",
        "observed": "refused" if matched else "not refused as expected",
        "evidence": matched[0] if matched else (problems[0] if problems else "the altered ledger was accepted"),
    }


def negative_controls(repo: Path) -> list[dict[str, Any]]:
    """Forgery and malformed-input controls, in memory only. None is a valid or simulated read."""
    ledger = _load(repo, cov.LEDGER)
    rc = _load(repo, prc.RECORD)
    pages_in_pdf = int(rc["pdf"]["pages"])

    def base() -> dict[str, Any]:
        return _base_attestation(rc)

    def relabel(led: dict[str, Any]) -> None:
        led["reads"][-1]["reader_kind"] = "person"

    def missing_statement(led: dict[str, Any]) -> None:
        att = base()
        del att["statement"]
        led["reads_by_a_person"].append(att)

    def malformed_digest(led: dict[str, Any]) -> None:
        att = base()
        att["pdf_sha256"] = "0" * 63 + "g"
        led["reads_by_a_person"].append(att)

    def extra_key(led: dict[str, Any]) -> None:
        att = base()
        att["agent_note"] = "not in the schema"
        led["reads_by_a_person"].append(att)

    def repeated_page(led: dict[str, Any]) -> None:
        att = base()
        att["pages"] = [1, 1]
        led["reads_by_a_person"].append(att)

    def page_outside_pdf(led: dict[str, Any]) -> None:
        att = base()
        att["pages"] = [pages_in_pdf + 1]
        led["reads_by_a_person"].append(att)

    def impossible_date(led: dict[str, Any]) -> None:
        att = base()
        att["date"] = "2026-02-30"
        led["reads_by_a_person"].append(att)

    def no_matching_read(led: dict[str, Any]) -> None:
        led["reads_by_a_person"].append(base())

    def mismatched_pages(led: dict[str, Any]) -> None:
        att = base()
        led["reads_by_a_person"].append(att)
        other = 2 if pages_in_pdf >= 2 else 1
        led["reads"].append(
            {
                "entry": att["decision_entry"],
                "candidate": rc["candidate"]["commit"],
                "pdf_sha256": att["pdf_sha256"],
                "reader_kind": "person",
                "pages_at_reading_size": [other],
                "how": "negative control only",
                "page_text_sha256": {str(other): rc["inspection"]["pages"][other - 1]["text_sha256"]},
            }
        )

    return [
        _control(repo, ledger, "a program's read relabelled as a person's without an attestation", relabel, ("holds no attestation",)),
        _control(repo, ledger, "an attestation without its statement", missing_statement, ("lacks statement",)),
        _control(repo, ledger, "an attestation whose PDF digest is not hexadecimal", malformed_digest, ("64 lowercase hexadecimal",)),
        _control(repo, ledger, "an attestation carrying a key outside the schema", extra_key, ("outside the attestation schema",)),
        _control(repo, ledger, "an attestation repeating a page", repeated_page, ("must not repeat a page",)),
        _control(repo, ledger, "an attestation naming a page outside the PDF", page_outside_pdf, ("pages must be pages 1 to",)),
        _control(repo, ledger, "an attestation dated on a day that does not exist", impossible_date, ("real calendar date",)),
        _control(repo, ledger, "an attestation with no matching person read", no_matching_read, ("no matching read",)),
        _control(repo, ledger, "a matching read covering other pages than the attestation", mismatched_pages, ("not the attestation's pages",)),
    ]


def build(repo: Path) -> dict[str, Any]:
    ledger = _load(repo, cov.LEDGER)
    ledger_problems = cov.ledger_problems(repo, ledger)
    if ledger_problems:
        raise PacketError("the paper-read ledger is refused: " + "; ".join(ledger_problems))
    rc = _load(repo, prc.RECORD)
    coverage = _load(repo, cov.RECORD)
    recon = _load(repo, reconcile.RECORD)
    pages_in_pdf = int(rc["pdf"]["pages"])
    rows = []
    for page_row in rc["inspection"]["pages"]:
        page = int(page_row["page"])
        cov_row = next((r for r in coverage["coverage"] if int(r["page"]) == page), None)
        readers = [] if cov_row is None else cov_row["read_at_reading_size_by"]
        program_entries = [str(r["entry"]) for r in readers if r["reader_kind"] == "program"]
        person_entries = [str(r["entry"]) for r in readers if r["reader_kind"] == "person"]
        rows.append(
            {
                "page": page,
                "text_sha256": page_row["text_sha256"],
                "program_read": "yes" if program_entries else "no",
                "program_read_entries": program_entries,
                "person_read": "yes" if person_entries else "no",
                "person_read_entries": person_entries,
                "owner_reading_unit": "covered by attestation" if person_entries else "still required for the full person read",
            }
        )
    program_pages = [int(r["page"]) for r in rows if r["program_read"] == "yes"]
    person_pages = [int(r["page"]) for r in rows if r["person_read"] == "yes"]
    person_missing = [int(r["page"]) for r in rows if r["person_read"] == "no"]
    attestations = len(ledger.get("reads_by_a_person", []))
    controls = negative_controls(repo)
    return {
        "schema": SCHEMA,
        "what": (
            "The owner's executable packet for the absent full-person read of the paper candidate: page accounting, "
            "the attestation schema, negative and rollback controls, and the separation of program from person reads. Not a result."
        ),
        "candidate": {
            "commit": rc["candidate"]["commit"],
            "record_state": recon["candidate_record"]["state"],
            "pdf_file": rc["pdf"]["file"],
            "pdf_sha256": rc["pdf"]["sha256"],
            "pages": pages_in_pdf,
            "page_read_entry_named_by_record": rc.get("page_read_entry", "none"),
        },
        "separation": {
            "rule": "a program's read and a person's read are separate columns and are never added",
            "program_pages_read_at_reading_size": program_pages,
            "person_pages_read_at_reading_size": person_pages,
            "person_pages_still_required": person_missing,
            "attestations_in_ledger": attestations,
            "person_read_state": "no attestation" if attestations == 0 else ("covers every page" if not person_missing else "partial"),
            "combined_total": "not computed",
        },
        "page_accounting": rows,
        "questions_waiting_for_a_person": coverage["summary"]["defects_that_need_a_person"],
        "attestation_schema": attestation_schema(pages_in_pdf),
        "owner_execution": {
            "before_reading": [
                "Run `make check-paper-read-accounts` and stop if the candidate record is stale.",
                "Use only the PDF named in this packet and verify its SHA-256 in full before reading.",
                "If the PDF is absent, rebuild it at the candidate commit in a separate worktree and verify the same digest; a digest mismatch means do not read it for this attestation.",
                "Read every page as printed at reading size, including tables, captions, appendices and references.",
            ],
            "while_reading": [
                "Keep notes outside the ledger until the read is finished.",
                "Do not let a program's read stand in for attention to the page; the program column is context, not credit.",
            ],
            "after_reading": [
                "Append a new dated decision entry in the first person or naming the reader; it must contain the reader's name, the full PDF SHA-256, the pages read and what was found.",
                "Write a prospective attestation JSON file outside the tracked tree with exactly the schema keys.",
                "Run `python3 scripts/paper_person_read_owner_packet.py --format-attestation <file>`; use `--allow-partial` only for an explicitly partial read.",
                "Only if it validates, paste both printed elements into docs/PAPER-READ-LEDGER.json in the same commit as regenerated accounts.",
                "Run `make paper-read-accounts`, `make paper-person-read-owner-packet`, and the two check targets before committing.",
            ],
        },
        "negative_controls": controls,
        "rollback": {
            "principle": "rollback is a new commit; pushed history and the original decision entry are not rewritten",
            "steps": [
                "Append a new dated decision entry naming the erroneous attestation and why it is withdrawn.",
                "In the same reversal commit remove the matching object from reads_by_a_person and the matching person object from reads; do not edit the original entry.",
                "Run `make paper-read-accounts` and `make paper-person-read-owner-packet` so every generated account is rebuilt from the corrected ledger.",
                "Run `make check-paper-read-accounts` and `make check-paper-person-read-owner-packet`; stop on any refusal.",
                "Run `make check-frozen` before commit; the rollback must not touch the frozen registrations, rubric, membership manifests or labels.",
                "Commit and push normally; never force-push a rewrite as rollback.",
            ],
            "acceptance": "the regenerated person column reflects only attestations that remain, and the negative controls still refuse malformed input",
            "not_a_rollback": [
                "editing the original decision entry",
                "changing a committed label or frozen input",
                "deleting the ledger entry without a new dated withdrawal entry",
                "force-pushing the branch",
            ],
        },
        "protected_paths_never_part_of_this_package": list(PROTECTED_PATHS),
        "limits": [
            "No program can tell who read or whether attention was paid.",
            "The schema and controls stop malformed or inconsistent claims; they do not stop a deliberate false attestation.",
            "A full person read is evidence about the read that occurred, not proof that the paper's claims are correct.",
        ],
    }


def _pages(pages: list[int]) -> str:
    if not pages:
        return "none"
    return ", ".join(str(p) for p in pages)


def render(packet: dict[str, Any]) -> str:
    cand = packet["candidate"]
    sep = packet["separation"]
    lines = [
        "# The owner's packet for the paper read by a person",
        "",
        f"Generated by `scripts/paper_person_read_owner_packet.py` from the candidate record, the page accounts and the ledger; do not edit. `{RECORD}` is the record form. No number here is a result.",
        "",
        f"**{NO_PERSON} of this candidate.**" if sep["person_read_state"] == "no attestation" else "**A person attestation is present in the ledger.**",
        "The program column below is not credit toward the person column, and the two are never added.",
        "",
        "## The object to read",
        "",
        "| | |",
        "|---|---|",
        f"| Candidate commit | `{cand['commit']}` |",
        f"| Candidate record state | `{cand['record_state']}` |",
        f"| PDF | `{cand['pdf_file']}` |",
        f"| PDF SHA-256 | `{cand['pdf_sha256']}` |",
        f"| Pages | {cand['pages']} |",
        f"| Read entry named by the record | `{cand['page_read_entry_named_by_record']}` |",
        "",
        "Use no other PDF. If this exact file is absent, rebuild it at the candidate commit in a separate worktree and verify the full SHA-256 before reading; a mismatch ends the attempt.",
        "",
        "## Page accounting",
        "",
        f"Pages with a program's read at reading size: {_pages(sep['program_pages_read_at_reading_size'])}.",
        f"Pages with a person's attested read: {_pages(sep['person_pages_read_at_reading_size'])}.",
        f"Pages still required for the full person read: {_pages(sep['person_pages_still_required'])}.",
        "",
        "| Page | Page text SHA-256 | Program read | Person read | Owner unit |",
        "|---|---|---|---|---|",
    ]
    for row in packet["page_accounting"]:
        lines.append(
            f"| {row['page']} | `{row['text_sha256']}` | {row['program_read']} ({', '.join(row['program_read_entries']) or 'none'}) | "
            f"{row['person_read']} ({', '.join(row['person_read_entries']) or 'none'}) | {row['owner_reading_unit']} |"
        )
    lines += [
        "",
        "Questions the coverage account marks as needing a person: " + (", ".join(packet["questions_waiting_for_a_person"]) or "none") + ".",
        "",
        "## How the owner executes the read",
        "",
    ]
    for title in ("before_reading", "while_reading", "after_reading"):
        lines.append(f"### {title.replace('_', ' ').capitalize()}")
        lines.append("")
        lines += [f"{i}. {step}" for i, step in enumerate(packet["owner_execution"][title], 1)]
        lines.append("")
    schema = packet["attestation_schema"]
    lines += [
        "## Attestation schema",
        "",
        f"Schema id `{schema['schema']}`. Keys outside the exact set are {schema['additional_keys']}.",
        "",
        "| Key | Shape |",
        "|---|---|",
    ]
    lines += [f"| `{key}` | {schema['types'][key]} |" for key in schema["exact_keys"]]
    lines += ["", "Provenance rules:"]
    lines += [f"- {rule}." for rule in schema["provenance_rules"]]
    lines += ["", "Owner-packet rules:"]
    lines += [f"- {rule}." for rule in schema["owner_packet_rules"]]
    lines += [
        "",
        f"Passing means: {schema['passing_means']}.",
        "",
        "A blank object to copy only after the read is:",
        "",
        "```json",
        json.dumps({key: f"<{key}>" for key in schema["exact_keys"]}, indent=2),
        "```",
        "",
        "The placeholder object is intentionally invalid. `--format-attestation` validates the completed file and prints the two ledger elements; it writes neither.",
        "",
        "## Negative controls",
        "",
        "Each alteration was made only in memory and presented to the ledger gate. None is a read, and none constructs a valid person read.",
        "",
        "| Control | Expected | Observed | Evidence |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {control['case']} | {control['expected']} | {control['observed']} | {control['evidence']} |" for control in packet["negative_controls"]
    ]
    rollback = packet["rollback"]
    lines += [
        "",
        "## Rollback controls",
        "",
        rollback["principle"] + ".",
        "",
    ]
    lines += [f"{i}. {step}" for i, step in enumerate(rollback["steps"], 1)]
    lines += [
        "",
        "Acceptance: " + rollback["acceptance"] + ".",
        "",
        "Not a rollback:",
    ]
    lines += [f"- {item}." for item in rollback["not_a_rollback"]]
    lines += [
        "",
        "Frozen inputs are outside this package: " + ", ".join(f"`{p}`" for p in packet["protected_paths_never_part_of_this_package"]) + ".",
        "",
        "## Limits",
        "",
    ]
    lines += [f"- {item}" for item in packet["limits"]]
    lines += [
        "",
        "This packet decides nothing and records no read. The owner's own dated entry is the only place a person's read can enter the repository.",
        "",
    ]
    return "\n".join(lines)


def write(repo: Path, packet: dict[str, Any]) -> None:
    _write_json(repo, RECORD, packet)
    (repo / RENDERED).write_text(render(json.loads((repo / RECORD).read_text())))


def check(repo: Path) -> dict[str, Any]:
    problems = []
    if not (repo / RECORD).exists():
        return {"problems": [f"{RECORD} does not exist; run `make paper-person-read-owner-packet`"], "packet": None}
    stored = _load(repo, RECORD)
    fresh = build(repo)
    if stored != fresh:
        keys = sorted(k for k in set(stored) | set(fresh) if stored.get(k) != fresh.get(k))
        problems.append(f"{RECORD} is not what the committed inputs give now (differs in: {', '.join(keys)}); run `make paper-person-read-owner-packet`")
    if not (repo / RENDERED).exists() or (repo / RENDERED).read_text() != render(stored):
        problems.append(f"{RENDERED} is not the rendering of {RECORD}")
    booleans = debt.no_boolean(stored)
    if booleans:
        problems.append(f"{RECORD} holds a boolean at {', '.join(booleans[:3])}; states are words here")
    accepted = [c["case"] for c in fresh["negative_controls"] if c["observed"] != "refused"]
    if accepted:
        problems.append("negative controls not refused: " + "; ".join(accepted))
    return {"problems": problems, "packet": fresh}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--format-attestation", type=Path, metavar="FILE")
    mode.add_argument("--schema", action="store_true")
    parser.add_argument("--allow-partial", action="store_true", help="with --format-attestation, do not require every candidate page")
    args = parser.parse_args(argv)
    try:
        if args.schema:
            rc = _load(_ROOT, prc.RECORD)
            print(json.dumps(attestation_schema(int(rc["pdf"]["pages"])), indent=2, ensure_ascii=False, sort_keys=True))
            return 0
        if args.format_attestation:
            try:
                prospective: Any = json.loads(args.format_attestation.read_text())
            except (OSError, json.JSONDecodeError) as exc:
                raise PacketError(f"{args.format_attestation}: not readable JSON: {exc}") from exc
            objects = insertion_objects(_ROOT, prospective, require_all_pages=not args.allow_partial)
            print(json.dumps(objects, indent=2, ensure_ascii=False, sort_keys=True))
            return 0
        if args.allow_partial:
            raise PacketError("--allow-partial is meaningful only with --format-attestation")
        if args.check:
            result = check(_ROOT)
            for problem in result["problems"]:
                print(f"FAIL: {problem}", file=sys.stderr)
            packet = result["packet"]
            if packet is None:
                print("paper person read owner packet: REFUSING, no packet")
            else:
                sep = packet["separation"]
                print(
                    "paper person read owner packet: "
                    f"{len(sep['program_pages_read_at_reading_size'])} pages with a program's read, "
                    f"{len(sep['person_pages_read_at_reading_size'])} with a person's; totals never added; "
                    f"negative controls {sum(c['observed'] == 'refused' for c in packet['negative_controls'])} of {len(packet['negative_controls'])} refused"
                )
            return 1 if result["problems"] else 0
        packet = build(_ROOT)
        write(_ROOT, packet)
        sep = packet["separation"]
        print(
            f"wrote {RECORD} and {RENDERED}: {len(sep['person_pages_still_required'])} pages still require the full person read; no read recorded"
        )
        return 0
    except PacketError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
