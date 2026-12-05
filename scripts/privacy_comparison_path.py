"""The first content-comparison path, rehearsed end to end without real private text.

`docs/PRIVACY-COMPARE.md` defines the pieces: canaries, an operator-local comparison, a closed
receipt schema, import on a clone without the key, and scans of published trees. This script
rehearses them as one path, using the commands the operator is told to run, in scratch
repositories only. One scratch machine holds a `docs/private/` of synthetic sentences and
canaries; the others never do. The report is `docs/PRIVACY-COMPARISON-PATH.{json,md}`.

The rehearsal is about boundaries, not about the real notes:

* what may leave the operator machine (the receipt file alone; not private text, private file
  names, canary values, or the HMAC key);
* what a clone without the key can and cannot verify (binding and schema, not honesty);
* whether the documented operator commands keep private files out of git and out of the clones;
* whether the comparison refuses planted verbatim, reflowed and canary-carrying leaks;
* what happens when the public protocol document is edited before or after the receipt.

Nothing printed into the report is raw command output. The random synthetic token, the random
private file name, the canaries and the key are used inside the temporary directory to test for
exposure and are never written to either artifact. No real `docs/private/` is read: this script
refuses to run its rehearsal anywhere but in the temporary scratch repositories it creates.

    python3 scripts/privacy_comparison_path.py           # write the report
    python3 scripts/privacy_comparison_path.py --check   # regenerate and compare, writing nothing
"""

from __future__ import annotations

import argparse
import copy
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
import privacy_receipt as pr  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier.privacy-comparison-path/1"
REPORT_JSON = "docs/PRIVACY-COMPARISON-PATH.json"
REPORT_MD = "docs/PRIVACY-COMPARISON-PATH.md"
HELD, FAILED = "held", "FAILED"
RECEIPT = pc.RECEIPT
PRIVATE_DIR = pc.PRIVATE_DIR

# The private sentences are synthetic. The random token makes exposure checks precise: if it is
# found outside the scratch operator's private directory, something carried private content.
_WORDS = (
    "otter", "audits", "harbour", "ledger", "beneath", "copper", "weathervane", "alternate",
    "thursday", "evening", "tide", "carefully",
)


class RehearsalFailed(Exception):
    """One rehearsal did not end as the protocol requires. Never carries private text."""


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        check=False,
        env={**os.environ, **pc._ST_ENV},
    )
    if check and proc.returncode != 0:
        raise RehearsalFailed(f"git {' '.join(args)} failed in a scratch repository")
    return proc


def _git_text(root: Path, *args: str) -> str:
    return _git(root, *args).stdout.decode("utf-8", errors="replace")


def _run(root: Path, argv: list[str], transcript: list[str]) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        argv,
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **pc._ST_ENV},
        timeout=120,
    )
    transcript.append(proc.stdout)
    transcript.append(proc.stderr)
    return proc


def _make(root: Path, target: str, transcript: list[str], *assignments: str) -> subprocess.CompletedProcess[str]:
    return _run(root, ["make", "-C", str(root), target, *assignments], transcript)


def _git_run(root: Path, transcript: list[str], *args: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **pc._ST_ENV},
    )
    transcript.append(proc.stdout)
    transcript.append(proc.stderr)
    return proc


def _scratch_operator(base: Path, name: str) -> Path:
    """A scratch operator with the protocol tools, the Makefile and the protocol document committed."""
    root = pr._scratch_repo(base, name)
    shutil.copyfile(_REPO_ROOT / "Makefile", root / "Makefile")
    shutil.copyfile(_REPO_ROOT / "docs" / "PRIVACY-COMPARE.md", root / "docs" / "PRIVACY-COMPARE.md")
    # Python writes bytecode beside the copied scripts when the make targets run. The real
    # repository ignores it; the scratch one must too, or `git add -A` would stage noise that is
    # neither the private-boundary rehearsal nor public content the operator meant to commit.
    with (root / ".gitignore").open("a", encoding="utf-8") as handle:
        handle.write("__pycache__/\n*.pyc\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "protocol tools")
    return root


def _clone(source: Path, target: Path) -> Path:
    subprocess.run(
        ["git", "clone", "-q", str(source), str(target)],
        check=True,
        capture_output=True,
        env={**os.environ, **pc._ST_ENV},
    )
    return target


def _row(rows: list[dict[str, str]], group: str, name: str, command: str, expected: str, observed: str, ok: bool) -> None:
    rows.append({
        "group": group,
        "name": name,
        "command": command,
        "expected": expected,
        "observed": observed,
        "result": HELD if ok else FAILED,
    })
    if not ok:
        raise RehearsalFailed(f"{name}: expected {expected}; observed {observed}")


def _needle_labels(needles: dict[str, bytes]) -> dict[str, bytes]:
    return {name: value for name, value in needles.items() if value}


def _exposure_in_bytes(data: bytes, needles: dict[str, bytes]) -> list[str]:
    return sorted(name for name, needle in _needle_labels(needles).items() if needle in data)


def _exposure_in_text(text: str, needles: dict[str, bytes]) -> list[str]:
    return _exposure_in_bytes(text.encode("utf-8", errors="replace"), needles)


def _scan_public_tree_and_objects(root: Path, needles: dict[str, bytes]) -> list[str]:
    """Labels of synthetic private material found in a shared clone's work tree, ref names or
    reachable objects. The scan reads reconstructed object content, not pack bytes."""
    found: set[str] = set()
    if os.path.lexists(root / PRIVATE_DIR):
        found.add("private path exists")
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if ".git" in rel.parts or not path.is_file() or path.is_symlink():
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        found.update(f"work tree {name}" for name in _exposure_in_bytes(data, needles))
    if (root / ".git").exists():
        refs = _git(root, "for-each-ref", "--format=%(refname)", check=False).stdout
        found.update(f"ref name {name}" for name in _exposure_in_bytes(refs, needles))
        listing = _git_text(root, "rev-list", "--objects", "--all")
        for sha in sorted({line.split(" ", 1)[0] for line in listing.splitlines() if line.strip()}):
            kind = _git_text(root, "cat-file", "-t", sha).strip()
            if kind not in {"blob", "commit", "tag", "tree"}:
                continue
            data = _git(root, "cat-file", kind, sha).stdout
            found.update(f"{kind} object {name}" for name in _exposure_in_bytes(data, needles))
    return sorted(found)


def _assert_no_exposure(transcript: list[str], needles: dict[str, bytes], *shared_roots: Path) -> None:
    exposed = set(_exposure_in_text("\n".join(transcript), needles))
    for root in shared_roots:
        exposed.update(_scan_public_tree_and_objects(root, needles))
    if exposed:
        # Labels only. The needle itself is never printed, even in a failure of a scratch rehearsal.
        raise RehearsalFailed("synthetic private material escaped the operator boundary: " + ", ".join(sorted(exposed)))


def _write_private(operator: Path, token: str, transcript: list[str]) -> dict[str, Any]:
    private = operator / PRIVATE_DIR
    private.mkdir(parents=True)
    filename = f"operator-note-{token}.md"
    words = [f"{word}{token}" for word in _WORDS]
    sentence = " ".join(words) + "."
    second = f"A second synthetic private sentence {token} with enough length and enough distinct words for the comparison."
    (private / filename).write_text(f"# synthetic\n\n{sentence}\n", encoding="utf-8")
    (private / f"loose-{token}.txt").write_text(second + "\n", encoding="utf-8")
    proc = _make(operator, "privacy-plant", transcript, "PER_FILE=1")
    if proc.returncode != 0:
        raise RehearsalFailed("privacy-plant failed in the scratch operator")
    canaries: set[str] = set()
    for path in private.rglob("*"):
        if path.is_file():
            canaries.update(match.group().decode() for match in pc.CANARY_RE.finditer(path.read_bytes()))
    return {"filename": filename, "sentence": sentence, "second": second, "canaries": canaries}


def _needles(token: str, material: dict[str, Any], operator: Path) -> dict[str, bytes]:
    key_path = operator / pc.KEY_FILE
    key = key_path.read_text(encoding="utf-8").strip().encode() if key_path.is_file() else b""
    values: dict[str, bytes] = {
        "private token": token.encode(),
        "private file name": str(material["filename"]).encode(),
        "HMAC key": key,
    }
    for index, canary in enumerate(sorted(material["canaries"])):
        values[f"canary {index + 1}"] = canary.encode()
    return values


def _commit_exactly(root: Path, path: str, message: str, transcript: list[str]) -> bool:
    _git_run(root, transcript, "add", "--", path)
    names = _git_text(root, "diff", "--cached", "--name-only").splitlines()
    if names != [path]:
        return False
    proc = _git_run(root, transcript, "commit", "-q", "-m", message)
    return proc.returncode == 0


def _check_current(root: Path, transcript: list[str]) -> tuple[int, str]:
    proc = _make(root, "check-privacy-compare", transcript, "REQUIRE=1")
    output = proc.stdout + proc.stderr
    return proc.returncode, output


def _honest_end_to_end(base: Path, rows: list[dict[str, str]]) -> dict[str, Any]:
    """The operator and courier paths, then the publication scan and a document-order probe."""
    token = "synthetic" + secrets.token_hex(8)
    transcript: list[str] = []
    operator = _scratch_operator(base, "honest-operator")
    shared_pull = _clone(operator, base / "honest-shared-pull")
    shared_courier = _clone(operator, base / "honest-shared-courier")
    material = _write_private(operator, token, transcript)

    # `git add -A` is the dangerous accidental step on the operator machine. In the scratch
    # operator it must stage nothing under docs/private/, because the ignore rule is in force.
    add_proc = _git_run(operator, transcript, "add", "-A")
    staged = _git_text(operator, "diff", "--cached", "--name-only").splitlines()
    listed = _git_text(operator, "ls-files").splitlines()
    status = _git_text(operator, "status", "--porcelain", "--untracked-files=all")
    boundary_ok = (
        add_proc.returncode == 0
        and not staged
        and not any(name.startswith(PRIVATE_DIR + "/") for name in listed)
        and PRIVATE_DIR not in status
    )
    _row(rows, "end-to-end", "private-files-stay-out-of-git", "git add -A", "nothing private staged, tracked or shown", "nothing private staged, tracked or shown" if boundary_ok else "a private path entered git", boundary_ok)

    att = _make(operator, "privacy-attest", transcript)
    receipt_path = operator / RECEIPT
    attest_ok = att.returncode == 0 and receipt_path.is_file()
    _row(rows, "end-to-end", "operator-attestation", "make privacy-attest", "exit zero and write the receipt", "exit zero and wrote the receipt" if attest_ok else "did not attest", attest_ok)
    receipt_bytes = receipt_path.read_bytes()
    needles = _needles(token, material, operator)
    clean_receipt = not _exposure_in_bytes(receipt_bytes, needles) and pc.CANARY_RE.search(receipt_bytes) is None
    _row(rows, "exposure", "receipt-carries-no-private-material", "receipt schema and byte scan", "no token, file name, key or canary value", "none found" if clean_receipt else "material found", clean_receipt)

    # Courier path: the receipt file is copied out of the public work tree, never out of
    # docs/private/. A dry run must validate it before a byte is written.
    outbox = base / "honest-outbox"
    outbox.mkdir()
    courier_file = outbox / "receipt.json"
    courier_file.write_bytes(receipt_bytes)
    dry = _make(shared_courier, "privacy-import-receipt", transcript, f"RECEIPT={courier_file}", "DRY=1")
    dry_ok = dry.returncode == 0 and not (shared_courier / RECEIPT).exists()
    _row(rows, "courier-path", "import-dry-run", "make privacy-import-receipt RECEIPT=<outbox> DRY=1", "validate and write nothing", "validated and wrote nothing" if dry_ok else "failed or wrote", dry_ok)
    imp = _make(shared_courier, "privacy-import-receipt", transcript, f"RECEIPT={courier_file}")
    imp_ok = imp.returncode == 0 and (shared_courier / RECEIPT).read_bytes() == receipt_bytes
    _row(rows, "courier-path", "import-receipt", "make privacy-import-receipt RECEIPT=<outbox>", "place the same bytes", "same bytes placed" if imp_ok else "not placed", imp_ok)
    code, output = _check_current(shared_courier, transcript)
    courier_current = code == 0 and "Operator-local comparison: CURRENT" in output and "keyed commitment was not verified" in output
    _row(rows, "courier-path", "courier-clone-current-but-unverified", "make check-privacy-compare REQUIRE=1", "CURRENT, with the keyed commitment explicitly unverified", "CURRENT and unverified" if courier_current else "not the expected state", courier_current)
    committed_alone = _commit_exactly(shared_courier, RECEIPT, "privacy comparison receipt (imported)", transcript)
    _row(rows, "courier-path", "imported-receipt-commits-alone", "git add receipt && git commit", "the receipt is the commit's only path", "only path" if committed_alone else "not alone", committed_alone)

    # Operator-push path: the same receipt committed alone on the machine that wrote it, then
    # pulled by a clone that never held docs/private/.
    operator_alone = _commit_exactly(operator, RECEIPT, "privacy comparison receipt", transcript)
    _row(rows, "operator-path", "operator-receipt-commits-alone", "git add receipt && git commit", "the receipt is the commit's only path", "only path" if operator_alone else "not alone", operator_alone)
    pull = _git_run(shared_pull, transcript, "pull", "-q", "--ff-only")
    code, output = _check_current(shared_pull, transcript)
    pull_current = pull.returncode == 0 and code == 0 and "Operator-local comparison: CURRENT" in output and "keyed commitment was not verified" in output
    _row(rows, "operator-path", "pulled-receipt-current-but-unverified", "git pull --ff-only && make check-privacy-compare REQUIRE=1", "CURRENT, with the keyed commitment explicitly unverified", "CURRENT and unverified" if pull_current else "not the expected state", pull_current)

    # What actually crosses the boundary: no synthetic private material in either shared clone,
    # in the objects its refs reach, or in any command output captured along the way.
    _assert_no_exposure(transcript, needles, shared_pull, shared_courier)
    _row(rows, "exposure", "nothing-private-crosses-to-shared-clones", "work-tree, ref, object and transcript scan", "no synthetic token, private file name, key or canary value", "none found", True)

    # Positive control for the scan itself: in a fourth scratch clone, deliberately write the
    # synthetic token as public text. The scan must see it in the work tree and, after a commit,
    # in a reachable blob. This clone never leaves the temporary directory.
    positive = _clone(shared_pull, base / "exposure-positive-control")
    (positive / "sentinel.txt").write_text(f"public sentinel {token}\n", encoding="utf-8")
    in_worktree = _scan_public_tree_and_objects(positive, needles)
    _git(positive, "add", "sentinel.txt")
    _git(positive, "commit", "-q", "-m", "sentinel")
    in_objects = _scan_public_tree_and_objects(positive, needles)
    (positive / PRIVATE_DIR).mkdir()
    with_private_path = _scan_public_tree_and_objects(positive, needles)
    scan_fires = (
        any(label.startswith("work tree private token") for label in in_worktree)
        and any(label.startswith("blob object private token") for label in in_objects)
        and "private path exists" in with_private_path
    )
    _row(rows, "exposure", "exposure-scan-positive-control", "plant the synthetic token in a scratch public file", "the scan finds it in the work tree, in a reachable blob and as a private path", "all three found" if scan_fires else "not all three found", scan_fires)

    # The clone without the key cannot tell an honest receipt from a well-formed typed one; the
    # operator machine can. The forged copy changes only the timestamp, so the schema still holds.
    valid = json.loads(receipt_bytes.decode())
    forged = copy.deepcopy(valid)
    forged["taken_utc"] = "2031-01-01T00:00:00Z"
    forged_file = outbox / "forged.json"
    forged_file.write_text(pc.render(forged), encoding="utf-8")
    clone_accepts = _make(shared_courier, "privacy-import-receipt", transcript, f"RECEIPT={forged_file}", "DRY=1")
    operator_rejects = _make(operator, "privacy-import-receipt", transcript, f"RECEIPT={forged_file}", "DRY=1")
    # `make` reports the recipe's failure as its own non-zero status (commonly 2), so the
    # rehearsal asks for a refusal and the protocol's reason, not for Python's exact exit integer.
    boundary = (
        clone_accepts.returncode == 0
        and "keyed commitment was not verified" in clone_accepts.stdout
        and operator_rejects.returncode != 0
        and "did not write this receipt" in operator_rejects.stderr
    )
    _row(rows, "attestation-boundary", "forgery-boundary", "make privacy-import-receipt RECEIPT=<forged> DRY=1", "accepted as unverifiable on the clone and refused by the key holder", "the boundary held" if boundary else "the boundary did not hold", boundary)

    # A published-tree scan is clean on a copy of public files, then refuses private content and a
    # bare copied canary. The target is outside every repository, as a download or build output is.
    download = base / "honest-download"
    download.mkdir()
    for rel in _git_text(shared_pull, "ls-files").splitlines():
        source = shared_pull / rel
        if source.is_file():
            target = download / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    clean_scan = _make(operator, "privacy-scan-tree", transcript, f"DIR={download}")
    clean_ok = clean_scan.returncode == 0
    _row(rows, "published-tree", "clean-download-scan", "make privacy-scan-tree DIR=<download>", "exit zero on public files", "exit zero" if clean_ok else "refused", clean_ok)
    (download / "README.md").write_text(material["sentence"] + "\n", encoding="utf-8")
    content_scan = _make(operator, "privacy-scan-tree", transcript, f"DIR={download}")
    content_refused = content_scan.returncode != 0 and "private line" in content_scan.stderr
    _row(rows, "published-tree", "private-content-in-download-refused", "make privacy-scan-tree DIR=<download>", "refuse without printing the sentence", "refused" if content_refused else "not refused", content_refused)
    (download / "README.md").write_text("A public sentence with no private material in it at all.\n", encoding="utf-8")
    canary = sorted(material["canaries"])[0]
    (download / "packed.bin").write_bytes(b"\x00" + canary.encode() + b"\xff")
    canary_scan = _make(operator, "privacy-scan-tree", transcript, f"DIR={download}")
    canary_refused = canary_scan.returncode != 0 and "canary in packed.bin" in canary_scan.stderr and canary not in canary_scan.stderr
    _row(rows, "published-tree", "copied-canary-in-download-refused", "make privacy-scan-tree DIR=<download>", "refuse and print only the token digest", "refused without the token" if canary_refused else "not the expected refusal", canary_refused)
    _assert_no_exposure(transcript, needles, shared_pull, shared_courier)

    # Editing the protocol document after the receipt makes the receipt stale: that file is a
    # public path the comparison at the receipt's commit never read in its edited form.
    doc = shared_pull / "docs" / "PRIVACY-COMPARE.md"
    doc.write_text(doc.read_text(encoding="utf-8") + "\nA scratch edit standing for the receipt-state paragraph.\n", encoding="utf-8")
    _git_run(shared_pull, transcript, "add", "docs/PRIVACY-COMPARE.md")
    _git_run(shared_pull, transcript, "commit", "-q", "-m", "rewrite receipt state")
    plain = _make(shared_pull, "check-privacy-compare", transcript)
    required = _make(shared_pull, "check-privacy-compare", transcript, "REQUIRE=1")
    stale = plain.returncode == 0 and "Operator-local comparison: STALE" in plain.stdout + plain.stderr and required.returncode != 0
    _row(rows, "document-order", "document-edited-after-receipt", "edit docs/PRIVACY-COMPARE.md after the receipt", "the receipt is STALE and REQUIRE=1 refuses", "STALE and refused" if stale else "not the expected state", stale)

    return {"operator": operator, "shared_pull": shared_pull, "shared_courier": shared_courier, "material": material, "token": token}


def _negative_rehearsal(base: Path, rows: list[dict[str, str]], kind: str) -> None:
    token = "negative" + secrets.token_hex(8)
    transcript: list[str] = []
    operator = _scratch_operator(base, f"{kind}-operator")
    material = _write_private(operator, token, transcript)
    if kind == "verbatim-leak":
        readme = operator / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8") + material["sentence"] + "\n", encoding="utf-8")
        message = "plant a verbatim private line"
        phrase = "private line"
    elif kind == "reflowed-leak":
        words = material["sentence"].replace(".", "").split()
        cut = len(words) // 2
        reflowed = " ".join(words[:cut]).upper() + "\n" + " ".join(words[cut:])
        (operator / "docs" / "INDEX.md").write_text(reflowed + "\n", encoding="utf-8")
        message = "plant a reflowed private run"
        phrase = "private word run"
    elif kind == "canary-copy":
        canary = sorted(material["canaries"])[0]
        (operator / "packed.bin").write_bytes(b"\x00" + canary.encode() + b"\xff")
        message = "copy a canary into a binary"
        phrase = "canary in public file"
    else:  # pragma: no cover - the caller names the three kinds above
        raise ValueError(kind)
    _git(operator, "add", "-A")
    _git(operator, "commit", "-q", "-m", message)
    proc = _make(operator, "privacy-attest", transcript)
    no_receipt = not (operator / RECEIPT).exists()
    refused = proc.returncode != 0 and phrase in proc.stderr and no_receipt
    needles = _needles(token, material, operator)
    clean_output = not _exposure_in_text("\n".join(transcript), needles)
    _row(rows, "negative", kind, "plant the leak, commit it, then make privacy-attest", f"refuse with `{phrase}` and write no receipt", "refused without exposing content" if refused and clean_output else "not the expected refusal", refused and clean_output)


def _document_first_rehearsal(base: Path, rows: list[dict[str, str]]) -> None:
    """The one order that can end CURRENT: a state-independent document edit before attestation."""
    token = "document" + secrets.token_hex(8)
    transcript: list[str] = []
    operator = _scratch_operator(base, "document-first-operator")
    shared = _clone(operator, base / "document-first-shared")
    doc = operator / "docs" / "PRIVACY-COMPARE.md"
    text = doc.read_text(encoding="utf-8")
    text = text.replace(
        "No receipt is committed.",
        "The receipt state is the state `make check-privacy-receipt` prints.",
        1,
    )
    doc.write_text(text, encoding="utf-8")
    _git(operator, "add", "docs/PRIVACY-COMPARE.md")
    _git(operator, "commit", "-q", "-m", "prepare the receipt path")

    def paragraph_pin_holds(root: Path) -> bool:
        """The exact shape of tests/test_privacy_compare.py's state pin, evaluated in scratch."""
        says_absent = "No receipt is committed" in (root / "docs" / "PRIVACY-COMPARE.md").read_text(encoding="utf-8")
        return says_absent == (not (root / RECEIPT).is_file())

    preparation_pin = paragraph_pin_holds(operator)
    material = _write_private(operator, token, transcript)
    att = _make(operator, "privacy-attest", transcript)
    alone = att.returncode == 0 and _commit_exactly(operator, RECEIPT, "privacy comparison receipt", transcript)
    final_pin = paragraph_pin_holds(operator)
    pin_shape = alone and not preparation_pin and final_pin
    _row(
        rows,
        "document-order",
        "document-pin-fails-only-in-preparation-gap",
        "evaluate the paragraph pin before and after the receipt carrier",
        "the preparation commit fails the pin and the receipt carrier passes it",
        "that shape held" if pin_shape else "not that shape",
        pin_shape,
    )
    pull = _git_run(shared, transcript, "pull", "-q", "--ff-only")
    code, output = _check_current(shared, transcript)
    current = alone and pull.returncode == 0 and code == 0 and "Operator-local comparison: CURRENT" in output
    _row(
        rows,
        "document-order",
        "state-independent-document-edit-before-receipt",
        "edit the document, commit it, attest, then commit the receipt alone",
        "the receipt can be CURRENT at its own carrier commit",
        "CURRENT" if current else "not CURRENT",
        current,
    )
    needles = _needles(token, material, operator)
    _assert_no_exposure(transcript, needles, shared)


def build_report() -> dict[str, Any]:
    """Run every rehearsal in a temporary directory and return the deterministic report."""
    rows: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="privacy-comparison-path-") as name:
        base = Path(name)
        honest_base = base / "honest"
        honest_base.mkdir()
        _honest_end_to_end(honest_base, rows)
        # Negative rehearsals are independent operators so one planted leak cannot contaminate another.
        for kind in ("verbatim-leak", "reflowed-leak", "canary-copy"):
            negative_base = base / kind
            negative_base.mkdir()
            _negative_rehearsal(negative_base, rows, kind)
        document_base = base / "document-first"
        document_base.mkdir()
        _document_first_rehearsal(document_base, rows)

    held = sum(1 for row in rows if row["result"] == HELD)
    failed = sum(1 for row in rows if row["result"] == FAILED)
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "what_this_is": (
            "A command-level rehearsal of the first docs/private content-comparison path in scratch repositories. "
            "One scratch operator holds synthetic private sentences and synthetic canaries; the shared clones never do. "
            "No real docs/private file is read, no real comparison is claimed, and raw command output is not copied here."
        ),
        "roles": [
            {
                "role": "operator machine",
                "machine_has": "docs/private/, the per-file canaries and the HMAC key",
                "may_send": "the public history and, as the only comparison artifact, docs/PRIVACY-COMPARE.json after the comparison finds nothing",
                "never_sends": "private text, private file names or counts, canary values, the HMAC key, or files copied out of docs/private/",
                "can_verify": "the keyed receipt commitment and whether the private corpus changed after the receipt",
            },
            {
                "role": "shared or integration machine",
                "machine_has": "the public clone and perhaps an imported receipt",
                "may_verify": "the receipt's closed schema, exact bytes, commit binding, tool digests, zero-finding fields, blob counts and canary absence",
                "cannot_verify": "that the comparison honestly ran; a schema-valid typed receipt is indistinguishable without the key",
                "must_do": "say the keyed commitment was not verified and never treat an absence record as a comparison",
            },
            {
                "role": "published tree scan",
                "machine_has": "a download or build output, not necessarily a checkout",
                "may_verify": "canary absence anywhere and, only on the operator machine, whole-line and word-run absence",
                "cannot_verify": "that the scanned bytes are what a host serves; it is a scan of one local directory",
            },
        ],
        "rehearsed_safe_path": [
            {
                "stage": "prepare",
                "action": "put the operator and the shared clone on the same clean full commit; the private directory exists only on the operator",
                "boundary": "a private path in a shared clone, or a tracked file differing from HEAD on the operator, stops the path",
            },
            {
                "stage": "plant",
                "action": "run make privacy-plant PER_FILE=1 on the operator",
                "boundary": "canary values and the key remain under docs/private/; the canary shape is public but no value is",
            },
            {
                "stage": "control the dangerous git step",
                "action": "exercise git add -A before attestation and require no private path to be staged, tracked or shown",
                "boundary": "if one is, stop; do not commit, push or attest",
            },
            {
                "stage": "attest",
                "action": "run make privacy-attest on the operator",
                "boundary": "any finding refuses and writes no receipt; locations and digests may be printed, private text may not",
            },
            {
                "stage": "carry only the receipt",
                "action": "either commit docs/PRIVACY-COMPARE.json alone on the operator and pull it, or copy that one public file to the shared clone and run the import dry run before the import",
                "boundary": "nothing is copied out of docs/private/; the receipt is byte-scanned and held to the closed schema before it is placed",
            },
            {
                "stage": "read the attestation boundary honestly",
                "action": "run make check-privacy-compare REQUIRE=1 on the shared clone",
                "boundary": "CURRENT is a binding and freshness statement only where the note says the keyed commitment was not verified; honesty is attested by the operator, not proved to the clone",
            },
            {
                "stage": "scan what would be published",
                "action": "run make privacy-scan-tree DIR=<download-or-build> on the operator before using that directory as a publication check",
                "boundary": "a clean scan is about that local directory only; it does not prove what a host serves",
            },
            {
                "stage": "resolve the document order explicitly",
                "action": "choose the receipt-state paragraph order before taking the real receipt",
                "boundary": "the rehearsal shows the order constraints and the transient pin failure; it does not make that operator decision",
            },
        ],
        "rehearsals": rows,
        "document_order_reading": [
            {
                "order": "edit the protocol document after the receipt",
                "observed": "STALE; REQUIRE=1 refuses",
                "meaning": "the edited document is a public path the comparison did not read",
            },
            {
                "order": "edit it before attestation, then commit the receipt alone",
                "observed": "CURRENT at the receipt's carrier commit in the scratch path",
                "meaning": "technically sufficient, but the preparation commit fails today's paragraph pin until the receipt carrier exists; whether a local unpushed preparation commit is acceptable, and what wording is honest there, remain the operator's decision",
            },
            {
                "order": "edit it together with the receipt",
                "observed": "already rehearsed as receipt_committed_with_a_document in docs/PRIVACY-CLOSE-ATTACKS.md",
                "meaning": "not CURRENT, because the document in the commit is not the document the comparison read",
            },
        ],
        "attestation_boundary": [
            "A receipt is evidence of operator attestation, not proof transferable to a keyless clone.",
            "The shared machine's correct output is CURRENT only together with the note that the keyed commitment was not verified.",
            "The key holder refuses a schema-valid receipt it did not write; the keyless clone accepts the same bytes only as unverifiable.",
            "Therefore publication requires operator attestation at the commit being published, or an explicit decision to rely on an unverifiable attestation.",
        ],
        "limits": [
            "The rehearsal uses synthetic text and scratch clones only; it is not evidence that the real docs/private/ has ever been compared.",
            "It does not choose the wording that resolves the receipt-state paragraph circularity, and it changes neither the receipt schema nor the close-order rule.",
            "Canary absence proves only that planted canary lines were not copied; a paraphrase, an encoded copy or a fragment below the word-run window can still escape detection.",
            "The object scan covers refs reachable in the scratch shared clones. It cannot inspect a second clone, a remote fork, or objects never referenced.",
            "No upload is performed or fetched here; the published-tree rehearsal scans a local directory standing for a download.",
        ],
        "counts": {
            "rehearsals": len(rows),
            "held": held,
            "failed": failed,
        },
    }
    if failed:
        raise RehearsalFailed(f"{failed} rehearsal(s) failed")
    return report


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out.extend("| " + " | ".join(row) + " |" for row in rows)
    return out


def render_md(report: dict[str, Any]) -> str:
    lines = [
        "# The first content-comparison path, rehearsed without real private text",
        "",
        "Generated by `python3 scripts/privacy_comparison_path.py` (`make privacy-comparison-path`); do not edit.",
        "`make check-privacy-comparison-path` and `tests/test_privacy_comparison_path.py` regenerate this report and compare it byte for byte.",
        "",
        report["what_this_is"],
        "",
        "The synthetic private token, private file names, canary values, HMAC key and raw command output are not in this report.",
        "Nothing here is evidence about the real `docs/private/`. It is evidence about whether the protocol's path and boundaries hold when the private material is synthetic and the machines are scratch clones.",
        "",
        "## The boundary the path is designed around",
        "",
    ]
    lines.extend(_table(
        ["role", "machine has", "may send or verify", "cannot or must never"],
        [
            [
                role["role"],
                role["machine_has"],
                role.get("may_send", role.get("may_verify", "")),
                role.get("never_sends") or "; ".join(part for part in (role.get("cannot_verify"), role.get("must_do")) if part),
            ]
            for role in report["roles"]
        ],
    ))
    lines.extend([
        "",
        "## The rehearsed safe path",
        "",
        "This is the path the rehearsals exercise. It is an operator-boundary design, not a decision that the operator has taken the real receipt or chosen the document-order answer.",
        "",
    ])
    lines.extend(_table(
        ["stage", "action", "boundary"],
        [[step["stage"], step["action"], step["boundary"]] for step in report["rehearsed_safe_path"]],
    ))
    lines.extend(["", "## Rehearsed steps and attacks", ""])
    lines.extend(_table(
        ["group", "rehearsal", "command", "expected", "observed", "result"],
        [[row["group"], row["name"], f"`{row['command']}`", row["expected"], row["observed"], row["result"]] for row in report["rehearsals"]],
    ))
    lines.extend([
        "",
        "A row named as a refusal is a successful rehearsal only when the command refuses for the reason named and writes no receipt.",
        "The exposure rows are byte scans of the receipt, the shared work trees, reachable git objects, ref names and captured command output. They use labels inside the script; no synthetic secret is printed even when a rehearsal fails.",
        "",
        "## The receipt-state document order",
        "",
    ])
    lines.extend(_table(
        ["order", "observed", "meaning"],
        [[row["order"], row["observed"], row["meaning"]] for row in report["document_order_reading"]],
    ))
    lines.extend([
        "",
        "This is the circularity the owner-facing path must answer: adding the receipt changes whether a document sentence about the receipt is true, while every public document edit is itself content that should have been compared. The rehearsal establishes the order constraints; it does not choose the wording or relax the test that pins today's paragraph.",
        "",
        "## Operator attestation boundary",
        "",
        *[f"- {line}" for line in report["attestation_boundary"]],
        "",
        "## Limits",
        "",
        *[f"- {line}" for line in report["limits"]],
        "",
        "## Counts",
        "",
        f"Rehearsals: {report['counts']['rehearsals']}; held: {report['counts']['held']}; failed: {report['counts']['failed']}.",
        "",
    ])
    return "\n".join(lines)


def comparable(payload: dict[str, Any]) -> dict[str, Any]:
    return payload


def write_report(root: Path, report: dict[str, Any]) -> None:
    (root / REPORT_JSON).write_text(render_json(report), encoding="utf-8")
    (root / REPORT_MD).write_text(render_md(report), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--check", action="store_true", help="regenerate and compare, writing nothing")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        report = build_report()
    except RehearsalFailed as exc:
        print(f"privacy-comparison-path: REFUSING, {exc}", file=sys.stderr)
        return 1
    fresh = {REPORT_JSON: render_json(report), REPORT_MD: render_md(report)}
    for rel, text in fresh.items():
        if pc.CANARY_RE.search(text.encode()):
            print(f"privacy-comparison-path: REFUSING, a canary-shaped string would be written to {rel}", file=sys.stderr)
            return 1
    if args.check:
        different = [rel for rel, text in fresh.items() if not (root / rel).is_file() or (root / rel).read_text(encoding="utf-8") != text]
        if different:
            print(f"privacy-comparison-path: {', '.join(different)} is not what this tree generates; run `make privacy-comparison-path`", file=sys.stderr)
            return 1
        print(f"privacy-comparison-path: {report['counts']['rehearsals']} rehearsals held; the committed report is what this tree generates")
        return 0
    write_report(root, report)
    print(f"privacy-comparison-path: wrote {REPORT_JSON} and {REPORT_MD}: {json.dumps(report['counts'], sort_keys=True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
