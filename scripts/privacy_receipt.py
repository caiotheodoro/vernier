"""The first privacy receipt: what a machine without `docs/private/` may record, and how a
receipt taken elsewhere enters this tree (`docs/PRIVACY-COMPARE.md`, "Before the first receipt").

`scripts/privacy_compare.py` writes a receipt only on the machine that holds `docs/private/`.
Every other machine has so far said, in prose, that the comparison "had nothing to compare".
This script gives that sentence a typed form and gives the receipt a door:

* an **absence record** (`docs/PRIVACY-ABSENCE.json`): written by `record-absence` on a machine
  where `docs/private/` does not exist. It says the content comparison did NOT run there, what
  did run (the gate's structural checks and the canary search), and on which commit. Its schema
  has no field in which a comparison result could be written, `private.comparison_ran` is the
  constant `false`, and no state it produces satisfies `--require-current`.
* **import** of a receipt taken on the operator's machine: `import FILE` holds the file to
  everything `privacy_compare.py check` requires before a byte is written, refuses an absence
  record offered as a receipt, and refuses to replace a receipt by one for an earlier commit.
* **controls**: each refusal above is shown to fire in scratch repositories, next to the honest
  case it must not refuse. `record-absence` writes nothing unless every control held.

    python3 scripts/privacy_receipt.py record-absence       # a machine without docs/private/
    python3 scripts/privacy_receipt.py import FILE [--dry-run]
    python3 scripts/privacy_receipt.py status [--require-current] [--no-history]
    python3 scripts/privacy_receipt.py controls

Nothing here reads a file under `docs/private/`, and nothing here creates that directory outside
a temporary scratch repository holding one synthetic sentence.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import privacy_compare as pc  # noqa: E402
import privacy_gate  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent

ABSENCE_SCHEMA = "vernier.privacy-absence/1"
ABSENCE = "docs/PRIVACY-ABSENCE.json"
PRIVATE_DIR = pc.PRIVATE_DIR
# The record hashes this script too. The receipt's own `tools` block is `pc.TOOLS` and is not
# changed by this file: a receipt's schema is the one `privacy_compare.py` wrote at its commit.
ABSENCE_TOOLS = (*pc.TOOLS, "scripts/privacy_receipt.py")
# A receipt `attest` writes is under two kilobytes. A larger file is not one, and is not read.
MAX_IMPORT_BYTES = 16 * 1024

CONTROL_KEYS = (
    "absence_never_current",
    "absence_offered_as_receipt_refused",
    "absence_refused_where_private_exists",
    "absence_with_comparison_claim_refused",
    "attest_refused_where_private_absent",
    "foreign_commit_receipt_refused",
    "honest_absence_accepted",
    "honest_receipt_imported",
    "no_content_printed",
    "rollback_refused",
    "tampered_receipt_refused_by_key_holder",
    "vacuous_receipt_refused",
)

GateError = pc.GateError
ReceiptError = pc.ReceiptError


def private_exists(root: Path) -> bool:
    """True for a directory, a file, or a symlink (dangling or not) at docs/private. Anything
    there means this machine is not one that may say the directory is absent."""
    return os.path.lexists(root / PRIVATE_DIR)


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise ReceiptError(message)


# --- the absence record --------------------------------------------------------------------------


def render(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def record_absence(
    root: Path, *, controls: dict[str, bool] | None = None, now: dt.datetime | None = None
) -> tuple[dict[str, Any] | None, list[str]]:
    """(record, findings) on a machine without docs/private/. The record is None when the gate
    or the canary search found something or a control did not hold. `controls=None` runs them."""
    if private_exists(root):
        raise GateError(
            f"{PRIVATE_DIR} exists here: this machine can run the comparison, so it may not record that "
            "it could not. Use `make privacy-attest`."
        )
    if privacy_gate.is_shallow(root):
        raise GateError("shallow clone: history cannot be searched, so what was searched cannot be recorded")
    dirty = [
        line
        for line in pc._git(root, "status", "--porcelain", "--untracked-files=no").splitlines()
        if line[3:] != ABSENCE
    ]
    if dirty:
        raise GateError(f"{len(dirty)} tracked file(s) differ from HEAD: a record names a commit, so record a committed tree")
    commit = pc._git(root, "rev-parse", "HEAD").strip()
    for path in ABSENCE_TOOLS:
        if pc._blob_at(root, commit, path) is None:
            raise GateError(f"{path} is not committed at HEAD: the record hashes the tools at its commit")

    gate, _ = privacy_gate.run(root, require_history=True)
    canaries, n_blobs = pc.scan_canaries(root, history=True)
    held = protocol_controls() if controls is None else controls
    findings = [*gate, *canaries, *(f"control `{name}` did not hold" for name in CONTROL_KEYS if not held.get(name))]
    record: dict[str, Any] = {
        "schema": ABSENCE_SCHEMA,
        "taken_utc": (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": commit,
        "tree": pc._git(root, "rev-parse", "HEAD^{tree}").strip(),
        "tools": {path: pc._sha256(pc._blob_at(root, commit, path) or b"") for path in ABSENCE_TOOLS},
        "private": {"present": False, "comparison_ran": False},
        "receipt_in_tree": (root / pc.RECEIPT).is_file(),
        "searched": {
            "public_files": len(privacy_gate._public_files(root)),
            "history_blobs": n_blobs,
            "history_all_refs": True,
            "commit_blobs": pc._commit_blob_count(root, commit),
        },
        "findings": {"gate": len(gate), "canary": len(canaries)},
        "controls": {name: bool(held.get(name)) for name in CONTROL_KEYS},
    }
    return (None if findings else record), findings


def validate_absence_schema(record: object) -> dict[str, Any]:
    """Closed schema, as the receipt's: booleans, non-negative integers, digests of public
    objects, a UTC second. There is no key under which a comparison's result fits."""
    _require(isinstance(record, dict), "absence record is not an object")
    assert isinstance(record, dict)
    expected = {"schema", "taken_utc", "commit", "tree", "tools", "private", "receipt_in_tree", "searched", "findings", "controls"}
    _require(set(record) == expected, f"absence record keys differ from the schema: {sorted(set(record) ^ expected)}")
    _require(record["schema"] == ABSENCE_SCHEMA, "unknown schema")
    _require(isinstance(record["taken_utc"], str) and pc._UTC.fullmatch(record["taken_utc"]) is not None, "taken_utc is not a UTC second")
    for name in ("commit", "tree"):
        _require(isinstance(record[name], str) and pc._HEX40.fullmatch(record[name]) is not None, f"{name} is not a 40-hex id")
    _require(isinstance(record["receipt_in_tree"], bool), "receipt_in_tree is not a boolean")

    def block(name: str, keys: tuple[str, ...]) -> dict[str, Any]:
        value = record[name]
        _require(isinstance(value, dict) and set(value) == set(keys), f"`{name}` keys differ from the schema")
        return dict(value)

    tools = block("tools", ABSENCE_TOOLS)
    _require(all(isinstance(v, str) and pc._HEX64.fullmatch(v) is not None for v in tools.values()), "`tools` holds a value that is not a SHA-256")
    private = block("private", ("present", "comparison_ran"))
    _require(private["present"] is False, "an absence record cannot say docs/private/ was present")
    _require(private["comparison_ran"] is False, "an absence record cannot say the comparison ran: that statement is a receipt's")
    searched = block("searched", ("public_files", "history_blobs", "history_all_refs", "commit_blobs"))
    _require(searched["history_all_refs"] is True, "`searched` is mistyped")
    _require(all(pc._is_int(searched[c]) for c in ("public_files", "history_blobs", "commit_blobs")), "`searched` holds a value that is not a count")
    found = block("findings", ("gate", "canary"))
    _require(all(pc._is_int(v) for v in found.values()), "`findings` holds a value that is not a count")
    held = block("controls", CONTROL_KEYS)
    _require(all(isinstance(v, bool) for v in held.values()), "`controls` holds a value that is not a boolean")
    return dict(record)


def verify_absence(root: Path, record: dict[str, Any]) -> None:
    """Hold a schema-valid absence record to this clone (a full clone). Raises ReceiptError."""
    commit = record["commit"]
    _require(pc._git_ok(root, "cat-file", "-e", f"{commit}^{{commit}}"), "the absence record names a commit this clone does not hold")
    _require(pc._git_ok(root, "merge-base", "--is-ancestor", commit, "HEAD"), "the absence record's commit is not an ancestor of HEAD")
    _require(pc._git(root, "rev-parse", f"{commit}^{{tree}}").strip() == record["tree"], "the absence record's tree is not its commit's tree")
    for path in ABSENCE_TOOLS:
        blob = pc._blob_at(root, commit, path)
        _require(blob is not None and pc._sha256(blob) == record["tools"][path], f"{path} at the absence record's commit is not the file the record hashed")
    nonzero = sorted(name for name, n in record["findings"].items() if n)
    _require(not nonzero, f"the absence record records findings: {', '.join(nonzero)}")
    failed = sorted(name for name, ok in record["controls"].items() if not ok)
    _require(not failed, f"the absence record records a control that did not hold: {', '.join(failed)}")
    searched = record["searched"]
    _require(searched["commit_blobs"] == pc._commit_blob_count(root, commit), "the absence record's count of blobs reachable from its commit is not this clone's")
    _require(searched["history_blobs"] >= searched["commit_blobs"], "the absence record searched fewer blobs than its own commit reaches")


def _changed_since(root: Path, commit: str) -> list[str]:
    return [
        path
        for path in pc._git(root, "diff", "--name-only", "-z", commit, "--").split("\0")
        if path and path not in (ABSENCE, pc.RECEIPT)
    ]


# --- the combined state --------------------------------------------------------------------------


def status(root: Path, *, history: bool, require_current: bool) -> tuple[str, list[str], list[str]]:
    """(state, findings, notes). The receipt's state is `privacy_compare.check`'s and governs
    whenever a receipt is in the tree. Without one, a valid absence record turns UNATTESTED
    into ABSENCE-RECORDED, which says only that the gap is written down for a commit."""
    state, findings, notes = pc.check(root, history=history, require_current=False)
    path = root / ABSENCE
    record: dict[str, Any] | None = None
    if path.is_file():
        try:
            text = path.read_text(encoding="utf-8")
            record = validate_absence_schema(json.loads(text))
            _require(text == render(record), "the absence record is not in the form `record-absence` writes")
            if privacy_gate.is_shallow(root):
                notes.append("shallow clone: the absence record was read and not placed in history")
                record = None
            else:
                verify_absence(root, record)
        except (ReceiptError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            findings.append(f"invalid absence record: {exc}")
            record = None
    if record is not None:
        changed = _changed_since(root, record["commit"])
        notes.append(
            f"absence record taken {record['taken_utc']} for commit {record['commit'][:12]}: "
            f"no content comparison ran there; {len(changed)} public path(s) changed since"
        )
        if private_exists(root):
            notes.append(f"{PRIVATE_DIR} exists here: the absence record is another machine's statement, and this machine can run `make privacy-attest`")
        if state == "UNATTESTED":
            state = "ABSENCE-RECORDED"
        elif state in {"STALE", "CURRENT"}:
            receipt_commit = json.loads((root / pc.RECEIPT).read_text(encoding="utf-8"))["commit"]
            if pc._git_ok(root, "merge-base", "--is-ancestor", record["commit"], receipt_commit):
                notes.append("the absence record is of a commit the receipt's commit includes: the receipt supersedes it")
            else:
                notes.append("the absence record is of a commit the receipt does not cover")
    if state in {"UNATTESTED", "ABSENCE-RECORDED"}:
        notes.append(f"this tree records no comparison of {PRIVATE_DIR}/ with any commit of this history")
    if require_current and state not in {"CURRENT", "INVALID"}:
        findings.append(f"--require-current: the comparison is {state} for this tree")
    return state, findings, notes


# --- import --------------------------------------------------------------------------------------


def _read_candidate(root: Path, source: Path) -> tuple[str, dict[str, Any]]:
    private = (root / PRIVATE_DIR).resolve()
    resolved = source.resolve()
    _require(not source.is_symlink() and source.is_file(), "the file to import is not a regular file")
    _require(resolved != private and private not in resolved.parents, f"the file to import is under {PRIVATE_DIR}/: nothing is copied out of that directory")
    _require(source.stat().st_size <= MAX_IMPORT_BYTES, f"the file to import is larger than {MAX_IMPORT_BYTES} bytes: not a receipt")
    data = source.read_bytes()
    _require(pc.CANARY_RE.search(data) is None, "the file to import carries a canary-shaped string")
    try:
        text = data.decode("utf-8")
        parsed = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReceiptError(f"the file to import is not UTF-8 JSON ({type(exc).__name__})") from None
    if isinstance(parsed, dict) and parsed.get("schema") == ABSENCE_SCHEMA:
        raise ReceiptError("the file to import is an absence record: it says no comparison ran, and cannot stand in for a receipt")
    receipt = pc.validate_schema(parsed)
    _require(text == pc.render(receipt), "the file to import is not in the form `attest` writes")
    return text, receipt


def import_receipt(root: Path, source: Path, *, dry_run: bool = False) -> tuple[dict[str, Any], list[str]]:
    """Validate a receipt taken on another machine against this clone and, if it holds, write
    it to docs/PRIVACY-COMPARE.json. Raises ReceiptError and writes nothing otherwise."""
    if privacy_gate._git(root, "rev-parse", "--is-inside-work-tree", check=False).stdout.strip() != "true":
        raise GateError(f"{root} is not a git work tree")
    text, receipt = _read_candidate(root, source)
    notes = pc.verify(root, receipt)
    target = root / pc.RECEIPT
    if target.is_file():
        try:
            old_text = target.read_text(encoding="utf-8")
            old = pc.validate_schema(json.loads(old_text))
            _require(old_text == pc.render(old), "not in the form `attest` writes")
            pc.verify(root, old)
        except (ReceiptError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ReceiptError(f"{pc.RECEIPT} in this tree is itself invalid ({exc}); remove it in a commit of its own before importing") from None
        if old_text == text:
            notes.append("this receipt is already the one in the tree; nothing written")
            return receipt, notes
        _require(
            pc._git_ok(root, "merge-base", "--is-ancestor", old["commit"], receipt["commit"]),
            "the tree already holds a receipt for a commit this one does not include: importing it would roll the comparison back",
        )
        _require(
            old["commit"] != receipt["commit"] or receipt["taken_utc"] >= old["taken_utc"],
            "the tree already holds a later receipt for the same commit",
        )
    changed = _changed_since(root, receipt["commit"])
    notes.append(f"receipt taken {receipt['taken_utc']} for commit {receipt['commit'][:12]}; {len(changed)} public path(s) changed since and are uncompared")
    if dry_run:
        notes.append("dry run: nothing written")
        return receipt, notes
    tmp = target.with_name(target.name + ".importing")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)
    return receipt, notes


# --- controls: every refusal fires, next to the honest case it must not refuse -------------------

# The scratch operator's one private sentence is built at run time with a random suffix on every
# word. The scratch repository carries this script, and a sentence typed here would be found in
# it by the comparison under test, which is the comparison working.
_SYNTHETIC_WORDS = ("otter", "audits", "harbour", "ledger", "beneath", "copper", "weathervane", "alternate", "thursday", "evening", "tide")


def _refused(call: Any, kind: type[Exception], said: list[str]) -> bool:
    try:
        call()
    except kind as exc:
        said.append(str(exc))
        return True
    except (GateError, ReceiptError) as exc:
        said.append(str(exc))
        return False
    return False


def _scratch_repo(base: Path) -> Path:
    root = base / "operator"
    (root / "docs").mkdir(parents=True)
    (root / "scripts").mkdir()
    pc._st_git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("docs/private/\n")
    (root / "README.md").write_text("A public sentence that has nothing to do with any private file at all.\n")
    (root / "docs" / "INDEX.md").write_text("A public document, so that a clone has a docs directory to write into.\n")
    for tool in ABSENCE_TOOLS:
        shutil.copy(_REPO_ROOT / tool, root / tool)
    pc._st_git(root, "add", "-A")
    pc._st_git(root, "commit", "-q", "-m", "init")
    return root


def protocol_controls() -> dict[str, bool]:
    """Run the protocol's refusals in scratch repositories. Two machines are simulated: `operator`
    holds a docs/private/ with one synthetic sentence, `clone` is a full clone without it. The
    scratch absence record carries its controls block filled in as held, since the block is what
    is being computed; it is never written outside the temporary directory."""
    nonce = secrets.token_hex(4)
    sentence = " ".join(word + nonce for word in _SYNTHETIC_WORDS)
    filled = dict.fromkeys(CONTROL_KEYS, True)
    said: list[str] = []
    out: dict[str, bool] = {}
    with tempfile.TemporaryDirectory(prefix="privacy-receipt-controls-") as tmp:
        base = Path(tmp)
        operator = _scratch_repo(base)
        clone = base / "clone"
        subprocess.run(["git", "clone", "-q", str(operator), str(clone)], check=True, capture_output=True, env={**os.environ, **pc._ST_ENV})

        # The clone: no docs/private/. It may record absence, and may not attest.
        out["attest_refused_where_private_absent"] = _refused(lambda: pc.attest(clone), GateError, said)
        record, findings = record_absence(clone, controls=filled)
        honest = record is not None and not findings
        if record is not None:
            (clone / ABSENCE).write_text(render(record))
        state, problems, notes = status(clone, history=True, require_current=False)
        said.extend([*problems, *notes])
        out["honest_absence_accepted"] = honest and state == "ABSENCE-RECORDED" and not problems
        state, problems, _ = status(clone, history=True, require_current=True)
        out["absence_never_current"] = state == "ABSENCE-RECORDED" and any("--require-current" in p for p in problems)
        out["absence_offered_as_receipt_refused"] = honest and _refused(lambda: import_receipt(clone, clone / ABSENCE), ReceiptError, said)
        if record is not None:
            claimed = {**record, "private": {"present": False, "comparison_ran": True}}
            (clone / ABSENCE).write_text(render(claimed))
            _, problems, _ = status(clone, history=True, require_current=False)
            said.extend(problems)
            out["absence_with_comparison_claim_refused"] = any("invalid absence record" in p for p in problems)
            (clone / ABSENCE).unlink()
        else:
            out["absence_with_comparison_claim_refused"] = False

        # The operator: docs/private/ exists. It may attest, and may not record absence.
        (operator / "docs" / "private").mkdir()
        out["absence_refused_where_private_exists"] = _refused(lambda: record_absence(operator, controls=filled), GateError, said)
        (operator / "docs" / "private" / "note.md").write_text(f"# note\n\n{sentence}\n")
        first, findings = pc.attest(operator)
        said.extend(findings)
        outbox = base / "outbox"
        outbox.mkdir()
        if first is None:
            return {**dict.fromkeys(CONTROL_KEYS, False), **out}
        (outbox / "first.json").write_text(pc.render(first))

        # The receipt travels to the clone and is imported there.
        try:
            _, notes = import_receipt(clone, outbox / "first.json")
            said.extend(notes)
            state, problems, notes = status(clone, history=True, require_current=True)
            said.extend([*problems, *notes])
            out["honest_receipt_imported"] = state == "CURRENT" and not problems and any("not verified" in n for n in notes)
        except (GateError, ReceiptError) as exc:
            said.append(str(exc))
            out["honest_receipt_imported"] = False

        vacuous = {**first, "private": {**first["private"], "present": False}}
        (outbox / "vacuous.json").write_text(pc.render(vacuous))
        out["vacuous_receipt_refused"] = _refused(lambda: import_receipt(clone, outbox / "vacuous.json"), ReceiptError, said)
        foreign = {**first, "commit": pc._sha256(nonce.encode())[:40]}
        (outbox / "foreign.json").write_text(pc.render(foreign))
        out["foreign_commit_receipt_refused"] = _refused(lambda: import_receipt(clone, outbox / "foreign.json"), ReceiptError, said)
        tampered = {**first, "compared": {**first["compared"], "public_files": first["compared"]["public_files"] + 1}}
        (outbox / "tampered.json").write_text(pc.render(tampered))
        out["tampered_receipt_refused_by_key_holder"] = _refused(lambda: import_receipt(operator, outbox / "tampered.json", dry_run=True), ReceiptError, said)

        # A second receipt for a later commit, then the first offered again.
        (operator / "README.md").write_text("A later public sentence the first comparison never read, forty characters and more.\n")
        pc._st_git(operator, "add", "-A")
        pc._st_git(operator, "commit", "-q", "-m", "edit")
        second, findings = pc.attest(operator)
        said.extend(findings)
        if second is None:
            out["rollback_refused"] = False
        else:
            (outbox / "second.json").write_text(pc.render(second))
            pc._st_git(clone, "pull", "-q", "--ff-only", "origin", "main")
            try:
                import_receipt(clone, outbox / "second.json")
                out["rollback_refused"] = _refused(lambda: import_receipt(clone, outbox / "first.json"), ReceiptError, said)
                out["rollback_refused"] = out["rollback_refused"] and (clone / pc.RECEIPT).read_text() == pc.render(second)
            except (GateError, ReceiptError) as exc:
                said.append(str(exc))
                out["rollback_refused"] = False
        printed = "\n".join(said).lower()
        out["no_content_printed"] = nonce not in printed
    return {name: bool(out.get(name)) for name in CONTROL_KEYS}


# --- cli -----------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0911, PLR0912
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("record-absence", help="a machine without docs/private/: record that the comparison did not run here")
    p_import = sub.add_parser("import", help="any clone: validate a receipt taken elsewhere and place it in the tree")
    p_import.add_argument("source", type=Path)
    p_import.add_argument("--dry-run", action="store_true", help="validate and report, write nothing")
    p_status = sub.add_parser("status", help="any clone: the receipt's state, and the absence record held to this history")
    p_status.add_argument("--require-current", action="store_true", help="fail unless a receipt covers exactly this tree; an absence record never does")
    p_status.add_argument("--no-history", action="store_true", help="do not search reachable blobs for canaries")
    sub.add_parser("controls", help="any clone: show each refusal of the protocol firing in scratch repositories")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.command == "controls":
            held = protocol_controls()
            for name, ok in sorted(held.items()):
                print(f"privacy-receipt: control {name}: {'held' if ok else 'FAILED'}")
            return 0 if all(held.values()) else 1
        if args.command == "record-absence":
            record, findings = record_absence(root)
            if record is None:
                for finding in findings:
                    print(f"privacy-receipt: {finding}", file=sys.stderr)
                print(f"privacy-receipt: REFUSING, {len(findings)} finding(s); no absence record written.", file=sys.stderr)
                return 1
            (root / ABSENCE).write_text(render(record), encoding="utf-8")
            print(f"privacy-receipt: {PRIVATE_DIR}/ is absent here. NO content comparison ran. Canary search: {record['searched']['public_files']} public files, {record['searched']['history_blobs']} reachable blobs, nothing found.")
            print(f"privacy-receipt: wrote {ABSENCE} for commit {record['commit'][:12]}; commit it alone, on top of that commit. It is not a receipt.")
            return 0
        if args.command == "import":
            try:
                receipt, notes = import_receipt(root, args.source, dry_run=args.dry_run)
            except ReceiptError as exc:
                print(f"privacy-receipt: REFUSING the import, nothing written: {exc}", file=sys.stderr)
                return 1
            for note in notes:
                print(f"privacy-receipt: note: {note}")
            if not args.dry_run:
                print(f"privacy-receipt: {pc.RECEIPT} now holds the receipt for commit {receipt['commit'][:12]}. Rewrite \"State of this tree\" in docs/PRIVACY-COMPARE.md and commit both together.")
            return 0
        state, findings, notes = status(root, history=not args.no_history, require_current=args.require_current)
    except GateError as exc:
        print(f"privacy-receipt: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    for note in notes:
        print(f"privacy-receipt: note: {note}")
    for finding in findings:
        print(f"privacy-receipt: {finding}", file=sys.stderr)
    if findings:
        print(f"privacy-receipt: REFUSING, {len(findings)} finding(s). Operator-local comparison: {state}.", file=sys.stderr)
        return 1
    print(f"privacy-receipt: no canary found. Operator-local comparison: {state}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
