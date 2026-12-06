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
* the record's **position**: a record is of one commit, and every later commit and every merge
  puts public paths and blobs in front of it that its search never read. `status` says whether
  the record is of this tree or behind it, and by how much; `--require-absence-of-tree` fails
  when it is behind. Being of this tree is a statement about the record's date. It is never
  `CURRENT`, which is a receipt's word.
* the record at a **closed head**: the commits that close an integration (the paper's build
  stamp, the CI run record, the handoff's status block) each name a commit, so they come after
  the record and no order of retakes ends with a record that is of the tree (the stamp names
  the record's commit, the record would name the stamp's). `--require-absence-of-close` is the
  requirement a final head can meet: the record is of this tree, or this tree is the record's
  apart from that **close residue**, commit by commit, and this run's own gate and canary
  search over the residue found nothing. Anything else is behind and is refused with the
  reason. `--require-absence-of-tree` is unchanged and still fails on residue.
* **import** of a receipt taken on the operator's machine: `import FILE` holds the file to
  everything `privacy_compare.py check` requires before a byte is written, refuses an absence
  record offered as a receipt, and refuses to replace a receipt by one for an earlier commit.
* **controls**: each refusal above is shown to fire in scratch repositories, next to the honest
  case it must not refuse. `record-absence` writes nothing unless every control held.

    python3 scripts/privacy_receipt.py record-absence       # a machine without docs/private/
    python3 scripts/privacy_receipt.py import FILE [--dry-run]
    python3 scripts/privacy_receipt.py status [--require-current] [--require-absence-of-tree] [--require-absence-of-close] [--no-history]
    python3 scripts/privacy_receipt.py close-plan           # offline, writes nothing: where the record stands in the close order
    python3 scripts/privacy_receipt.py controls

Nothing here reads a file under `docs/private/`, and nothing here creates that directory outside
a temporary scratch repository holding one synthetic sentence.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import privacy_compare as pc  # noqa: E402
import privacy_gate  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent

# /2: the controls block gained the seven controls on merged histories. A /1 record stays a
# valid dated statement of what its own script ran (twelve controls, none on a merged history):
# it is read, said to be of the earlier schema, and never passes `--require-absence-of-tree`.
# It is retaken, not converted. `record-absence` writes /2 only.
ABSENCE_SCHEMA = "vernier.privacy-absence/2"
ABSENCE_SCHEMA_V1 = "vernier.privacy-absence/1"
ABSENCE_SCHEMA_PREFIX = "vernier.privacy-absence/"
ABSENCE = "docs/PRIVACY-ABSENCE.json"
PRIVATE_DIR = pc.PRIVATE_DIR
# The record hashes this script too. The receipt's own `tools` block is `pc.TOOLS` and is not
# changed by this file: a receipt's schema is the one `privacy_compare.py` wrote at its commit.
ABSENCE_TOOLS = (*pc.TOOLS, "scripts/privacy_receipt.py")
# A receipt `attest` writes is under two kilobytes. A larger file is not one, and is not read.
MAX_IMPORT_BYTES = 16 * 1024

CONTROL_KEYS = (
    "absence_behind_after_merge_refused_where_required",
    "absence_from_unmerged_branch_refused",
    "absence_never_current",
    "absence_of_this_tree_accepted_where_required",
    "absence_offered_as_receipt_refused",
    "absence_refused_where_private_exists",
    "absence_with_comparison_claim_refused",
    "attest_refused_where_private_absent",
    "foreign_commit_receipt_refused",
    "honest_absence_accepted",
    "honest_receipt_imported",
    "merged_head_receipt_imported",
    "no_content_printed",
    "receipt_from_before_merge_never_current",
    "rollback_refused",
    "sibling_branch_receipt_refused_after_merge",
    "tampered_receipt_refused_by_key_holder",
    "unmerged_branch_receipt_refused",
    "vacuous_receipt_refused",
)

MERGE_CONTROL_KEYS = (
    "absence_behind_after_merge_refused_where_required",
    "absence_from_unmerged_branch_refused",
    "absence_of_this_tree_accepted_where_required",
    "merged_head_receipt_imported",
    "receipt_from_before_merge_never_current",
    "sibling_branch_receipt_refused_after_merge",
    "unmerged_branch_receipt_refused",
)
CONTROL_KEYS_BY_SCHEMA = {
    ABSENCE_SCHEMA: CONTROL_KEYS,
    ABSENCE_SCHEMA_V1: tuple(name for name in CONTROL_KEYS if name not in MERGE_CONTROL_KEYS),
}

# The close residue: the only files a commit may change between the record's own commit and a
# closed head (`scripts/ci_record_close.py`, `RECORD_FILES` and `STAMP`; the handoff only inside
# its generated status block, the stamp only in its revision line). They are typed here and not
# imported, so that the rule is in a script the record hashes and the scratch repositories
# carry; `tests/test_privacy_close_order.py` holds them equal to the close's own.
CLOSE_RUN_RECORD = ("docs/CI-RUNS.json", "docs/CI-RUNS.md")
CLOSE_HANDOFF = "docs/HANDOFF.md"
CLOSE_STAMP = "paper/generated/provenance.tex"
CLOSE_RESIDUE = (*CLOSE_RUN_RECORD, CLOSE_HANDOFF, CLOSE_STAMP)
CLOSE_STATUS_BEGIN = "<!-- ci-runs-status:begin (generated by scripts/ci_runs_status.py --write; do not edit) -->"
CLOSE_STATUS_END = "<!-- ci-runs-status:end -->"
_CLOSE_STATUS_BLOCK = re.compile(re.escape(CLOSE_STATUS_BEGIN) + r".*?" + re.escape(CLOSE_STATUS_END), re.DOTALL)
_CLOSE_REV_LINE = re.compile(r"\\newcommand\{\\vernierGitRev\}\{[^}]*\}")
OF_THIS_TREE, CLOSE_RESIDUE_ONLY, BEHIND = "of-this-tree", "close-residue", "behind"
# What the two patterns above leave open, and the guards below close (docs/PRIVACY-CLOSE-ATTACKS.md):
# both are removed wherever they match, so a second block or a second revision line is invisible
# to a comparison of what is left; and the revision line admits any text without a brace. The
# stamp's value is therefore held to the commit git determines, as `export_paper_tables.py`
# cuts it; the two lengths are typed here for the same reason the residue list is.
_CLOSE_REV_VALUE = re.compile(r"\\newcommand\{\\vernierGitRev\}\{([^}]*)\}")
_CLOSE_REV_HEX = re.compile(r"[0-9a-f]{7,40}")
CLOSE_REGULAR_FILE = ("100644", "blob")

# The controls of the close order. They are run by `controls` and by `record-absence`, which
# writes nothing when one fails, and they are NOT written into the record: its `controls` block
# and its schema stay `/2`, because a new key in a dated record is a change to rule 19 of the
# registered-boundary gate and to the fuzz reports that pin that gate's digest, which is the
# integration's to make (docs/PRIVACY-COMPARE.md, "The close order").
CLOSE_CONTROL_KEYS = (
    "close_canary_in_commit_message_refused",
    "close_canary_in_residue_refused",
    "close_empty_commit_refused",
    "close_handoff_prose_outside_block_refused",
    "close_hidden_index_flag_refused",
    "close_merge_after_record_refused",
    "close_non_residue_path_refused",
    "close_path_added_and_removed_refused",
    "close_record_not_carried_alone_refused",
    "close_record_of_tree_accepted",
    "close_replace_ref_refused",
    "close_residue_accepted_where_required",
    "close_residue_binary_refused",
    "close_residue_never_current",
    "close_residue_not_regular_file_refused",
    "close_residue_refused_by_fresh",
    "close_run_record_not_json_refused",
    "close_second_revision_line_refused",
    "close_second_status_block_refused",
    "close_stamp_beyond_revision_line_refused",
    "close_stamp_not_content_commit_refused",
    "close_stamp_with_run_record_refused",
    "close_uncommitted_residue_edit_refused",
    "close_untracked_file_refused",
)

GateError = pc.GateError
ReceiptError = pc.ReceiptError


def private_exists(root: Path) -> bool:
    """True for a directory, a file, or a symlink (dangling or not) at docs/private. Anything
    there means this machine is not one that may say the directory is absent."""
    return os.path.lexists(root / PRIVATE_DIR)


def private_holders(root: Path) -> list[str]:
    """Where a `docs/private` sits on this machine as far as git can say: this work tree, and
    every other work tree of this repository (`git worktree list`). A linked work tree of a
    checkout that holds the directory is the same machine, and the comparison can run there.
    Labels only; nothing under the directory is opened. A second clone on the same disk is not
    seen, and nothing in git could show it."""
    held = ["this work tree"] if private_exists(root) else []
    here = root.resolve()
    listing = privacy_gate._git(root, "worktree", "list", "--porcelain", check=False).stdout if (root / ".git").exists() else ""
    others = 0
    for line in listing.splitlines():
        if line.startswith("worktree "):
            other = Path(line[len("worktree "):])
            if other.resolve() != here and os.path.lexists(other / PRIVATE_DIR):
                others += 1
    if others:
        held.append(f"{others} other work tree(s) of this repository")
    return held


def _private_reasons(root: Path) -> list[str]:
    """Why an absence record is not what a head rests on here: the directory is on this machine."""
    held = private_holders(root)
    if not held:
        return []
    return [
        f"{PRIVATE_DIR} exists on this machine ({' and '.join(held)}): the comparison can run here, so a head read here does not rest on "
        "another machine's statement that it could not. Run `make privacy-attest` and carry the receipt"
    ]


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
    if private_holders(root):
        raise GateError(
            f"{PRIVATE_DIR} exists in another work tree of this repository: this machine can run the comparison, so it may not "
            "record that it could not. Use `make privacy-attest` in the work tree that holds it."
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
    # What no blob holds: commit and tag objects, the names of refs and of tree entries. A record
    # is not taken over a history that carries a canary there (docs/PRIVACY-CLOSE-ATTACKS.md).
    canaries = [*canaries, *scan_commit_text(root), *scan_names(root)]
    held = protocol_controls() if controls is None else controls
    # Run where the protocol's own are run, and not recorded (see CLOSE_CONTROL_KEYS).
    closing = close_controls() if controls is None else dict.fromkeys(CLOSE_CONTROL_KEYS, True)
    findings = [
        *gate, *canaries,
        *(f"control `{name}` did not hold" for name in CONTROL_KEYS if not held.get(name)),
        *(f"control `{name}` did not hold" for name in CLOSE_CONTROL_KEYS if not closing.get(name)),
    ]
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
    schema = record.get("schema")
    _require(
        not (isinstance(schema, str) and schema.startswith(ABSENCE_SCHEMA_PREFIX) and schema not in CONTROL_KEYS_BY_SCHEMA),
        f"the absence record is of schema `{schema}`, which no version of this script up to this one wrote. "
        f"Retake it with `make privacy-record-absence` ({ABSENCE_SCHEMA})",
    )
    expected = {"schema", "taken_utc", "commit", "tree", "tools", "private", "receipt_in_tree", "searched", "findings", "controls"}
    _require(set(record) == expected, f"absence record keys differ from the schema: {sorted(set(record) ^ expected)}")
    _require(isinstance(schema, str) and schema in CONTROL_KEYS_BY_SCHEMA, "unknown schema")
    assert isinstance(schema, str)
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
    held = block("controls", CONTROL_KEYS_BY_SCHEMA[schema])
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


# The paper's build stamp (D111, `scripts/export_paper_tables.py`). It names the newest commit that
# changed any path but itself, so it is committed after every other commit, the record's included;
# and it is a public path, so committing it puts the record behind. No order of the two commits
# leaves both `make check-paper-stamp` and `--require-absence-of-tree` passing on one head. The
# note below says when the stamp is the whole of the distance. It relaxes nothing: the record is
# behind and `--require-absence-of-tree` fails as for any other path.
PAPER_STAMP = "paper/generated/provenance.tex"
STAMP_ALONE_NOTE = (
    f"the one public path changed since the record is {PAPER_STAMP}, the paper's build stamp, which is committed after every "
    "other commit (D111): the record is behind by the stamp alone, the nearest a stamped head can be to its record"
)


def _changed_since(root: Path, commit: str) -> list[str]:
    return [
        path
        for path in pc._git(root, "diff", "--name-only", "-z", commit, "--").split("\0")
        if path and path not in (ABSENCE, pc.RECEIPT)
    ]


def _untracked(root: Path) -> list[str]:
    """Files in the work tree that git neither tracks nor ignores, the two records apart."""
    return [
        path
        for path in pc._git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
        if path and path not in (ABSENCE, pc.RECEIPT)
    ]


def absence_position(root: Path, record: dict[str, Any]) -> dict[str, Any]:
    """Where a verified absence record stands against this work tree (a full clone). Counts and
    booleans only. `of_this_tree` is true when no tracked public path differs from the record's
    commit, no untracked public file sits in the work tree and no blob has entered this history
    since: the two record files apart, the tree and the history under it are what the record's
    machine searched. It says nothing about `docs/private/`.

    `blobs_since` counts blobs reachable from HEAD and not from the record's commit, the two
    record files' own apart. A merge brings in the blobs of every commit on the merged side,
    including ones whose paths the merge result no longer shows, so it can be above nought while
    `paths_changed` is nought."""
    commit = record["commit"]
    changed = _changed_since(root, commit)
    untracked = _untracked(root)
    since = f"{commit}..HEAD"
    tools_changed = []
    for path in ABSENCE_TOOLS:
        here = root / path
        if not here.is_file() or pc._sha256(here.read_bytes()) != record["tools"][path]:
            tools_changed.append(path)
    carried_alone: bool | None = None
    carrier = pc._git(root, "log", "-1", "--format=%H", "--", ABSENCE).strip()
    if carrier and pc._blob_at(root, carrier, ABSENCE) == render(record).encode():
        parents = pc._git(root, "rev-list", "--parents", "-1", carrier).split()[1:]
        touched = [p for p in pc._git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", carrier).split("\0") if p]
        carried_alone = parents == [commit] and touched == [ABSENCE]
    entered = [
        line
        for line in pc._git(root, "rev-list", "--objects", since).splitlines()
        if line.split(" ", 1)[-1] not in (ABSENCE, pc.RECEIPT)
    ]
    blobs = pc._count_blobs(root, entered) if entered else 0
    return {
        "schema_is_this_scripts": record["schema"] == ABSENCE_SCHEMA,
        "of_this_tree": not changed and not untracked and not blobs,
        "paths_changed": len(changed),
        "untracked_public_files": len(untracked),
        "commits_since": int(pc._git(root, "rev-list", "--count", since).strip()),
        "merges_since": int(pc._git(root, "rev-list", "--count", "--merges", since).strip()),
        "blobs_since": blobs,
        "tools_changed": tools_changed,
        # None: the record's bytes are not committed here (just written, or edited since).
        "carried_alone_on_its_commit": carried_alone,
    }


def _position_notes(record: dict[str, Any], pos: dict[str, Any]) -> list[str]:
    head = (
        f"absence record taken {record['taken_utc']} for commit {record['commit'][:12]}: no content comparison ran there; "
        f"{pos['paths_changed']} public path(s) changed since"
    )
    if pos["of_this_tree"]:
        notes = [head + ": the record is of this tree. That dates the record; it compares nothing"]
    else:
        notes = [
            head
            + (f", {pos['untracked_public_files']} untracked public file(s) are in the work tree" if pos["untracked_public_files"] else "")
            + f"; the record is BEHIND this tree by {pos['commits_since']} commit(s), {pos['merges_since']} of them merge(s), "
            f"and {pos['blobs_since']} blob(s) entered this history after the record's search"
        ]
    if pos["tools_changed"]:
        notes.append(
            f"{len(pos['tools_changed'])} of the {len(ABSENCE_TOOLS)} scripts the record hashed differ here ({', '.join(pos['tools_changed'])}): "
            "the record's gate, search and controls were those of its commit, not this tree's"
        )
    if not pos["schema_is_this_scripts"]:
        notes.append(
            f"the absence record is of schema `{record['schema']}`: its script ran {len(record['controls'])} controls, none of them on a history "
            f"with merges. This script runs {len(CONTROL_KEYS)} and writes `{ABSENCE_SCHEMA}`; the record is retaken, not converted"
        )
    if pos["carried_alone_on_its_commit"] is False:
        notes.append("the commit that carries the record is not a commit of the record alone on top of the record's commit, as `record-absence` asks")
    return notes


# --- the record at a closed head -----------------------------------------------------------------


def _outside(pattern: re.Pattern[str], blob: bytes | None) -> str | None:
    if blob is None:
        return None
    try:
        return pattern.sub("", blob.decode("utf-8"))
    except UnicodeDecodeError:
        return None


def _entry(root: Path, rev: str, path: str) -> tuple[str, str] | None:
    """(mode, type) of `path` in the tree of `rev`; None where the tree has no such entry."""
    line = pc._git(root, "ls-tree", rev, "--", path).strip()
    if not line:
        return None
    mode, kind = line.split(None, 3)[:2]
    return mode, kind


def content_commit(root: Path, rev: str) -> str:
    """The newest commit at or under `rev` that changed any path but the stamp: the commit a
    stamp written on top of `rev` names (`scripts/export_paper_tables.py`, D111)."""
    return pc._git(root, "log", "-1", "--format=%H", rev, "--", ".", f":(exclude){CLOSE_STAMP}").strip()


def _regular_file_reasons(root: Path, parent: str, commit: str, touched: list[str]) -> list[str]:
    """A close rewrites four regular files. A symlink, a submodule entry, an executable bit, a
    file a commit deletes or first adds is none of them: a link's target and a submodule's
    history are read by no search here."""
    return [
        f"commit {commit[:12]} leaves `{path}` other than a regular file before and after (a link, a submodule entry, a mode change, added or deleted)"
        for path in touched
        if path in CLOSE_RESIDUE and not (_entry(root, parent, path) == _entry(root, commit, path) == CLOSE_REGULAR_FILE)
    ]


def _text_reasons(root: Path, commit: str, touched: list[str]) -> list[str]:
    """The residue is covered by a search of text. Bytes that are not UTF-8 text, or a run
    record that is not a JSON object, are not what a close writes and can carry what the
    search does not read as written."""
    reasons = []
    for path in touched:
        if path not in CLOSE_RESIDUE or _entry(root, commit, path) != CLOSE_REGULAR_FILE:
            continue
        blob = pc._blob_at(root, commit, path) or b""
        try:
            text = blob.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        if text is None or "\0" in text:
            reasons.append(f"commit {commit[:12]} leaves `{path}` as bytes that are not UTF-8 text")
        elif path == CLOSE_RUN_RECORD[0]:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
            if not isinstance(parsed, dict):
                reasons.append(f"commit {commit[:12]} leaves `{path}` as something other than one JSON object")
    return reasons


def _single_pattern_reasons(root: Path, parent: str, commit: str, touched: list[str]) -> list[str]:
    """Both patterns are removed wherever they match before the rest is compared, so a second
    status block or a second revision line would be free text. Each file holds exactly one."""
    reasons = []
    for path, count, what in (
        (CLOSE_HANDOFF, lambda t: (t.count(CLOSE_STATUS_BEGIN), t.count(CLOSE_STATUS_END), len(_CLOSE_STATUS_BLOCK.findall(t))), "ci-runs-status block"),
        (CLOSE_STAMP, lambda t: (len(_CLOSE_REV_LINE.findall(t)),), "revision line"),
    ):
        if path not in touched:
            continue
        for rev in (parent, commit):
            blob = pc._blob_at(root, rev, path)
            try:
                text = (blob or b"").decode("utf-8")
            except UnicodeDecodeError:
                text = ""
            if set(count(text)) != {1}:
                reasons.append(f"commit {commit[:12]} changes `{path}`, which does not hold exactly one {what} before and after")
                break
    return reasons


def _stamp_value_reasons(root: Path, parent: str, commit: str, touched: list[str], since: str | None) -> list[str]:
    """The revision line is the one place of the stamp a close may rewrite, so its value is held
    to what git determines: hexadecimal, and (where the record's commit is given) a prefix of
    the newest commit under this one that changed any path but the stamp, which the record's
    commit precedes. Nothing typed fits."""
    if CLOSE_STAMP not in touched:
        return []
    try:
        values = _CLOSE_REV_VALUE.findall((pc._blob_at(root, commit, CLOSE_STAMP) or b"").decode("utf-8"))
    except UnicodeDecodeError:
        values = []
    if len(values) != 1:
        return []  # `_single_pattern_reasons` says so
    value = values[0]
    if not _CLOSE_REV_HEX.fullmatch(value):
        return [f"commit {commit[:12]} writes a revision line into `{CLOSE_STAMP}` that is not a commit id"]
    if since is None:
        return []
    named = content_commit(root, parent)
    if not named.startswith(value) or not pc._git_ok(root, "merge-base", "--is-ancestor", since, named) or named == since:
        return [f"commit {commit[:12]} writes a revision line into `{CLOSE_STAMP}` that does not name the content commit under it, after the record's"]
    return []


def _shape_reasons(commit: str, touched: list[str]) -> list[str]:
    """`make ci-record-close` commits the run record with the handoff, and the stamp alone. A
    commit that changes no path, or the stamp together with the run record, is not a step of it."""
    if not touched:
        return [f"commit {commit[:12]} changes no path: no step of a close makes such a commit, and its message is read by no search of blobs"]
    if CLOSE_STAMP in touched and any(p in touched for p in (*CLOSE_RUN_RECORD, CLOSE_HANDOFF)):
        return [f"commit {commit[:12]} changes `{CLOSE_STAMP}` together with the run record: a close commits the stamp alone"]
    return []


def _residue_commit_reasons(root: Path, parent: str, commit: str, since: str | None = None) -> list[str]:
    """Why one single-parent commit is not a commit of the close: a path outside the four, the
    handoff changed outside its generated block, the stamp changed beyond its revision line;
    and, since the attacks of `docs/PRIVACY-CLOSE-ATTACKS.md`, a residue path that is not a
    regular text file before and after, a run record that is not a JSON object, a second status
    block or revision line, a revision line that is not a commit id (with `since`, the record's
    commit: not the content commit under it), an empty commit, the stamp committed with the run
    record."""
    touched = [p for p in pc._git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", commit).split("\0") if p]
    short = commit[:12]
    reasons = []
    outside = sorted(p for p in touched if p not in CLOSE_RESIDUE)
    if outside:
        shown = ", ".join(f"`{p}`" for p in outside[:5]) + (f" and {len(outside) - 5} more" if len(outside) > 5 else "")
        reasons.append(f"commit {short} changes {len(outside)} path(s) that no close writes: {shown}")
    for path, pattern, part in (
        (CLOSE_HANDOFF, _CLOSE_STATUS_BLOCK, "outside its ci-runs-status block"),
        (CLOSE_STAMP, _CLOSE_REV_LINE, "in more than its revision line"),
    ):
        if path in touched:
            was, now = _outside(pattern, pc._blob_at(root, parent, path)), _outside(pattern, pc._blob_at(root, commit, path))
            if was is None or now is None or was != now:
                reasons.append(f"commit {short} changes `{path}` {part}")
    reasons += _regular_file_reasons(root, parent, commit, touched)
    reasons += _text_reasons(root, commit, touched)
    reasons += _single_pattern_reasons(root, parent, commit, touched)
    reasons += _stamp_value_reasons(root, parent, commit, touched, since)
    reasons += _shape_reasons(commit, touched)
    return reasons


def close_residue(root: Path, record: dict[str, Any], rev: str = "HEAD", *, carried: str = ABSENCE, rendered: bytes | None = None) -> dict[str, Any]:
    """Whether the history from a verified record's commit to `rev` is the record's own commit
    followed by commits of a close and nothing else. From committed objects only, so it can be
    asked of any commit that includes the record's; the work tree is `absence_standing`'s.

    It holds when all of these do, and `reasons` names each that does not:

    1. the first commit after the record's is the one that carries the record: one parent, the
       record's commit, and no other file (`rev` has at least that commit);
    2. no commit after it has two parents: a merge brings in a history the record never read,
       whatever its tree shows;
    3. every commit after it changes only `CLOSE_RESIDUE` paths, the handoff only inside its
       generated status block and the stamp only in its revision line. This is asked of each
       commit and not of the two end trees, so a file added by one commit and removed by the
       next is seen: its blob is in the history the record's search did not read.
    4. each such commit is a step a close makes (`_residue_commit_reasons`): the four paths stay
       regular UTF-8 text files, the run record one JSON object, the handoff with one status
       block, the stamp with one revision line naming the content commit under it; no commit
       is empty and none carries the stamp together with the run record.

    `blobs` counts the blobs that entered since (the record files' own apart); under 1 to 3 each
    is a version of one of the four files.

    `carried` and `rendered` ask the same of a receipt (`receipt_residue`): the file that names
    the commit, and its bytes. The default is the absence record."""
    commit = record["commit"]
    expected = render(record).encode() if rendered is None else rendered
    listed = [line.split() for line in pc._git(root, "rev-list", "--reverse", "--parents", f"{commit}..{rev}").splitlines() if line]
    reasons: list[str] = []
    paths: set[str] = set()
    after = 0
    if not listed:
        reasons.append("the record is not committed on top of its commit: a closed head carries it in a commit of its own")
    for index, (sha, *parents) in enumerate(listed):
        if len(parents) != 1:
            reasons.append(f"commit {sha[:12]} is a merge: it brings in a history the record's search did not read")
            continue
        touched = [p for p in pc._git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", sha).split("\0") if p]
        if index == 0:
            if parents != [commit] or touched != [carried] or pc._blob_at(root, sha, carried) != expected:
                reasons.append(f"commit {sha[:12]}, the first after the record's, is not a commit of the record alone")
            continue
        after += 1
        if ABSENCE in touched or pc.RECEIPT in touched:
            reasons.append(f"commit {sha[:12]} changes a record file after the record's own commit")
        reasons += _residue_commit_reasons(root, parents[0], sha, since=commit)
        paths.update(p for p in touched if p in CLOSE_RESIDUE)
    entered = [
        line
        for line in pc._git(root, "rev-list", "--objects", f"{commit}..{rev}").splitlines()
        if line.split(" ", 1)[-1] not in (ABSENCE, pc.RECEIPT)
    ]
    return {
        "holds": not reasons,
        "reasons": reasons,
        "commits_after_the_records_own": after,
        "paths": sorted(paths),
        "blobs": pc._count_blobs(root, entered) if entered else 0,
    }


def close_clone_reasons(root: Path) -> list[str]:
    """Why this clone cannot be asked about a closed head at all, whatever the record's standing.
    Both are local state no push carries, so the answer here would not be another clone's:

    * replace refs or a grafts file make git show a history other than the one the commits
      record (a merge can be shown as a commit with one parent);
    * an index entry marked assume-unchanged or skip-worktree hides an edit to a tracked file
      from `git status`, which is what "no tracked file differs from HEAD" is read from."""
    reasons = []
    replaced = [line for line in pc._git(root, "for-each-ref", "--format=%(refname)", "refs/replace/").splitlines() if line]
    git_dir = Path(pc._git(root, "rev-parse", "--git-common-dir").strip())
    grafts = (git_dir if git_dir.is_absolute() else root / git_dir) / "info" / "grafts"
    if replaced or grafts.is_file():
        reasons.append(
            f"this clone holds {len(replaced)} replace ref(s)" + (" and a grafts file" if grafts.is_file() else "")
            + ": git shows it a history that the commits themselves do not record"
        )
    hidden = [line for line in pc._git(root, "ls-files", "-v").splitlines() if line[:1].islower() or line[:1] == "S"]
    if hidden:
        reasons.append(f"{len(hidden)} tracked file(s) are marked assume-unchanged or skip-worktree: git does not report an edit to them")
    unreported = unreported_edits(root, flagged={line[2:] for line in hidden})
    if unreported:
        reasons.append(
            f"{len(unreported)} tracked file(s) differ from HEAD in their bytes or their executable bit and git reports no edit to them: "
            "a filter, a conversion or `core.fileMode` in this clone's configuration stands between the work tree and what git compares"
        )
    reasons += close_environment_reasons(root)
    return reasons


def unreported_edits(root: Path, *, flagged: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Tracked paths whose work-tree file is not HEAD's, read from the bytes and not from git's
    answer, among the paths `git status` does not list (and that are not in `flagged`, which the
    caller has already refused).

    `git status` compares what a clean filter, an end-of-line conversion or an encoding
    conversion makes of a file, and with `core.fileMode=false` it does not compare the
    executable bit. Each is set in `.git/config` or `.git/info/attributes`, which no push
    carries: a clone so configured says "no tracked file differs from HEAD" of a work tree that
    differs. Here the blob id of the file's own bytes is computed without git and compared with
    the id HEAD's tree records; a link is compared by its target and a submodule entry is left
    out. A committed `.gitattributes` that converts a file would be reported here on every
    clone; this repository has none, and one that gains it has to change this function."""
    nul = chr(0)
    listed = {line[3:] for line in pc._git(root, "status", "--porcelain", "-z", "--untracked-files=no").split(nul) if line}
    algorithm = pc._git(root, "rev-parse", "--show-object-format").strip() or "sha1"
    differing = []
    for entry in pc._git(root, "ls-tree", "-r", "-z", "HEAD").split(nul):
        if not entry:
            continue
        meta, path = entry.split(chr(9), 1)
        mode, kind, oid = meta.split(" ")
        if kind != "blob" or path in listed or path in flagged:
            continue
        file = root / path
        data: bytes | None
        if mode == "120000":
            data = os.fsencode(os.readlink(file)) if file.is_symlink() else None
        elif file.is_symlink() or not file.is_file():
            data = None
        else:
            data = file.read_bytes()
            if bool(file.stat().st_mode & 0o100) != (mode == "100755"):
                data = None
        if data is None or hashlib.new(algorithm, b"blob " + str(len(data)).encode() + bytes(1) + data).hexdigest() != oid:
            differing.append(path)
    return differing


# Variables that make git read a history, an object store, an index or a work tree other than
# this clone's own. None is state a push carries, and none is in `.git`: a grafts file named by
# GIT_GRAFT_FILE, or replace refs under a GIT_REPLACE_REF_BASE that is not `refs/replace/`, show
# a merge as a commit with one parent exactly as the two that `close_clone_reasons` reads do.
CLOSE_GIT_ENVIRONMENT = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_DIR", "GIT_GRAFT_FILE", "GIT_INDEX_FILE", "GIT_NAMESPACE",
    "GIT_OBJECT_DIRECTORY", "GIT_REPLACE_REF_BASE", "GIT_SHALLOW_FILE", "GIT_WORK_TREE",
)


def close_environment_reasons(root: Path) -> list[str]:
    """The variables of `CLOSE_GIT_ENVIRONMENT` that are set for this run. `GIT_INDEX_FILE` is
    let through when it names this clone's own index, which is how git sets it for a hook."""
    names = []
    for name in CLOSE_GIT_ENVIRONMENT:
        value = os.environ.get(name)
        if value is None:
            continue
        if name == "GIT_INDEX_FILE":
            done = subprocess.run(["git", "-C", str(root), "rev-parse", "--absolute-git-dir"], capture_output=True, text=True, check=False, env={k: v for k, v in os.environ.items() if k != name})
            if done.returncode == 0 and (root / value).resolve() == (Path(done.stdout.strip()) / "index").resolve():
                continue
        names.append(name)
    if not names:
        return []
    return [f"the environment sets {', '.join(names)}: git is shown a history, an index or a work tree that is not this clone's own"]


def _raw_objects(root: Path, shas: list[str], kinds: tuple[bytes, ...]) -> Iterator[tuple[str, bytes]]:
    """(sha, the object's bytes as git stores them) for each listed object of one of `kinds`."""
    proc = subprocess.Popen(["git", "-C", str(root), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert proc.stdin is not None and proc.stdout is not None
    try:
        for sha in shas:
            proc.stdin.write(sha.encode() + b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header) != 3:
                continue
            data = proc.stdout.read(int(header[2]))
            proc.stdout.read(1)
            if header[1] in kinds:
                yield sha, data
    finally:
        proc.stdin.close()
        proc.wait()


def _lines(root: Path, *args: str) -> list[str]:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if done.returncode != 0:
        raise GateError(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return [line for line in done.stdout.decode("utf-8", "replace").splitlines() if line]


def scan_commit_text(root: Path, rev: str = "HEAD") -> list[str]:
    """A canary-shaped string anywhere in a commit object or an annotated tag object: the
    message, the author, committer and tagger fields, and every other header (an `encoding`
    line, a signature). `scan_canaries` reads blobs; none of these is one, and each is pushed
    with the history. Every commit that `rev` or any ref reaches is read, as the blob search
    reads every ref's blobs. The object is named; the token is reported by digest."""
    findings: list[str] = []
    commits = _lines(root, "rev-list", "--all", rev)
    for sha, data in _raw_objects(root, commits, (b"commit",)):
        findings.extend(
            f"canary in the message or identity of commit {sha[:12]} (token digest {pc._sha256(match.group())[:12]})"
            for match in pc.CANARY_RE.finditer(data)
        )
    tags = [line.split()[0] for line in _lines(root, "for-each-ref", "--format=%(objectname) %(objecttype)") if line.endswith(" tag")]
    for sha, data in _raw_objects(root, tags, (b"tag",)):
        findings.extend(
            f"canary in the text of tag object {sha[:12]} (token digest {pc._sha256(match.group())[:12]})" for match in pc.CANARY_RE.finditer(data)
        )
    return findings


def scan_names(root: Path, rev: str = "HEAD") -> list[str]:
    """A canary-shaped string in a name: of a ref (a branch, a tag, any other), or of an entry
    of any tree that `rev` or a ref reaches (a file or a directory called by the token). A name
    is in no blob and in no commit's text, and a push carries both kinds. Tree objects are read
    as git stores them, so a name is seen under every path it was ever committed at. Counts
    and digests only: the name is not printed."""
    findings = [
        f"canary in the name of a ref (token digest {pc._sha256(match.group())[:12]})"
        for line in _lines(root, "for-each-ref", "--format=%(refname)")
        for match in pc.CANARY_RE.finditer(line.encode())
    ]
    objects = [line.split(" ", 1)[0] for line in _lines(root, "rev-list", "--objects", "--all", rev)]
    for sha, data in _raw_objects(root, objects, (b"tree",)):
        findings.extend(
            f"canary in the name of an entry of tree {sha[:12]} (token digest {pc._sha256(match.group())[:12]})" for match in pc.CANARY_RE.finditer(data)
        )
    return findings


def receipt_residue(root: Path, receipt: dict[str, Any]) -> dict[str, Any]:
    """`close_residue`, asked of a receipt: whether the history from the receipt's commit to
    HEAD is the commit that carries the receipt alone, followed by commits of a close and
    nothing else, with a clean work tree. A receipt that is STALE in this way is behind by the
    stamp and the run record only; one that is STALE in any other way does not cover what the
    head holds."""
    residue = close_residue(root, receipt, carried=pc.RECEIPT, rendered=pc.render(receipt).encode())
    reasons = list(residue["reasons"])
    dirty = [line[3:] for line in pc._git(root, "status", "--porcelain", "--untracked-files=no").splitlines() if line[3:] not in (ABSENCE, pc.RECEIPT)]
    if dirty:
        reasons.append(f"{len(dirty)} tracked file(s) differ from HEAD: a close is of what is committed")
    untracked = _untracked(root)
    if untracked:
        reasons.append(f"{len(untracked)} untracked public file(s) are in the work tree")
    return {**residue, "holds": not reasons, "reasons": reasons}


def receipt_behind_reasons(root: Path, receipt: dict[str, Any]) -> list[str]:
    """Why a STALE receipt is behind this head by more than a close writes; empty when it is
    behind by close residue only (`receipt_residue`)."""
    reasons: list[str] = receipt_residue(root, receipt)["reasons"]
    return reasons


def absence_standing(root: Path, record: dict[str, Any], pos: dict[str, Any]) -> tuple[str, list[str], dict[str, Any]]:
    """(standing, reasons, residue) of a verified record in this work tree. One of three:

    `of-this-tree`    `absence_position` says so: nothing public differs and no blob entered.
    `close-residue`   `close_residue` holds at HEAD, no tracked file differs from HEAD, no
                      untracked public file is in the work tree, and the record's schema and
                      hashed tools are this tree's.
    `behind`          anything else; `reasons` says why it is not close residue.

    None of the three is a statement about `docs/private/`."""
    residue = close_residue(root, record)
    if pos["of_this_tree"]:
        return OF_THIS_TREE, [], residue
    reasons = list(residue["reasons"])
    dirty = [
        line[3:]
        for line in pc._git(root, "status", "--porcelain", "--untracked-files=no").splitlines()
        if line[3:] not in (ABSENCE, pc.RECEIPT)
    ]
    if dirty:
        reasons.append(f"{len(dirty)} tracked file(s) differ from HEAD: a close is of what is committed")
    if pos["untracked_public_files"]:
        reasons.append(f"{pos['untracked_public_files']} untracked public file(s) are in the work tree")
    if pos["tools_changed"]:
        reasons.append(f"the hashed scripts differ from the record's: {', '.join(pos['tools_changed'])}")
    if not pos["schema_is_this_scripts"]:
        reasons.append(f"the record is of schema `{record['schema']}`, not `{ABSENCE_SCHEMA}`")
    return (BEHIND if reasons else CLOSE_RESIDUE_ONLY), reasons, residue


def _standing_notes(standing: str, reasons: list[str], residue: dict[str, Any]) -> list[str]:
    if standing == CLOSE_RESIDUE_ONLY:
        return [
            f"standing in the close order: {CLOSE_RESIDUE_ONLY}. This tree is the record's apart from what a close writes: "
            f"{residue['commits_after_the_records_own']} commit(s) after the record's own, no merge, changing only "
            f"{', '.join(residue['paths'])} ({residue['blobs']} blob(s)). The record's machine did not read those; the record is not retaken for them"
        ]
    if standing == BEHIND:
        return [f"standing in the close order: {BEHIND}, not close residue: {reason}" for reason in reasons]
    return [f"standing in the close order: {OF_THIS_TREE}"]


def close_plan(root: Path) -> tuple[int, list[str]]:
    """(exit code, lines): where the record stands in the close order and the next step. Offline,
    writes nothing, runs no search. 0 when a closed head could rest on the record as it is."""
    prefix: list[str] = []
    if (root / pc.RECEIPT).is_file():
        try:
            text = (root / pc.RECEIPT).read_text(encoding="utf-8")
            receipt = pc.validate_schema(json.loads(text))
            _require(text == pc.render(receipt), "the receipt is not in the form `attest` writes")
            pc.verify(root, receipt)
        except (ReceiptError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            return 1, [f"invalid receipt: {exc}"]
        if not pc.uncompared(root, receipt):
            return 0, ["a receipt is in the tree, is CURRENT and governs: the close asks nothing of the absence record (`make check-privacy-receipt`)."]
        stale = receipt_residue(root, receipt)
        if stale["holds"] and not close_clone_reasons(root) and not private_holders(root):
            return 0, [
                f"the receipt in the tree is of commit {receipt['commit'][:12]} and is STALE by close residue only: the comparison is of that commit, and the residue was compared with nothing.",
                "next: nothing to retake. `make check-privacy-receipt CLOSE=1` runs the gate and the canary search over this tree and history.",
            ]
        prefix = [f"the receipt in the tree is of commit {receipt['commit'][:12]} and is STALE by more than a close writes: it does not excuse the close; the absence record is asked instead."]
    code, lines = _close_plan_of_record(root)
    held = _private_reasons(root)
    if held:
        return 1, [*prefix, *lines, *held]
    return code, [*prefix, *lines]


def _close_plan_of_record(root: Path) -> tuple[int, list[str]]:
    retake = "run `make privacy-record-absence` on the clean head after the last commit that is not the close's, and commit the file alone"
    path = root / ABSENCE
    if not path.is_file():
        return 1, [f"no absence record is in the tree: {retake}."]
    if privacy_gate.is_shallow(root):
        return 1, ["shallow clone: the record cannot be placed in history, so nothing can be said of the close."]
    try:
        text = path.read_text(encoding="utf-8")
        record = validate_absence_schema(json.loads(text))
        _require(text == render(record), "the absence record is not in the form `record-absence` writes")
        verify_absence(root, record)
    except (ReceiptError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        return 1, [f"invalid absence record: {exc}", f"next: {retake}."]
    pos = absence_position(root, record)
    standing, reasons, residue = absence_standing(root, record, pos)
    lines = [f"the absence record is of commit {record['commit'][:12]}; no content comparison ran there or here.", *_standing_notes(standing, reasons, residue)]
    clone = close_clone_reasons(root)
    if clone:
        return 1, [*lines, *(f"this clone cannot answer for a closed head: {reason}" for reason in clone), "next: remove that local state, or ask in a fresh clone."]
    if standing == BEHIND:
        return 1, [*lines, f"next: {retake}; then the paper stamp alone, the push, and `make ci-record-close` on the green head."]
    if standing == OF_THIS_TREE:
        if pos["carried_alone_on_its_commit"] is not True:
            return 1, [*lines, "next: commit the record alone on top of the commit it names."]
        return 0, [
            *lines,
            "next: `make paper-tables` and commit the stamp alone, push, wait for the run, `make ci-record-close`. "
            "Any other commit from here puts the record behind and it is retaken.",
        ]
    return 0, [*lines, "next: nothing to retake. `make check-privacy-receipt CLOSE=1` runs the gate and the canary search over this tree and history."]


# --- the combined state --------------------------------------------------------------------------


def status(  # noqa: PLR0912, PLR0915
    root: Path, *, history: bool, require_current: bool, require_absence_of_tree: bool = False, require_absence_of_close: bool = False
) -> tuple[str, list[str], list[str]]:
    """(state, findings, notes). The receipt's state is `privacy_compare.check`'s and governs
    whenever a receipt is in the tree. Without one, a valid absence record turns UNATTESTED
    into ABSENCE-RECORDED, which says only that the gap is written down for a commit.

    `require_absence_of_tree` is for the close of an integration on a machine without
    `docs/private/`: with no receipt in the tree, it fails unless a valid record is of this tree
    (`absence_position`). It does not make the state anything but ABSENCE-RECORDED, and where a
    receipt governs it asks nothing, since the record is then not what the tree rests on.

    `require_absence_of_close` is for a closed head, which the stamp and the run record put one
    step past any record (`absence_standing`). With no receipt in the tree it fails unless a
    valid record of this script's schema, carried alone on its commit, is of this tree or
    behind it by close residue only, and unless this run's privacy gate (history required) and
    canary search of every reachable blob find nothing: the residue is searched here, by the
    scripts the record hashed, since the record's machine never read it. The state stays
    ABSENCE-RECORDED. It also fails where `docs/private/` exists on the machine asking (D209):
    such a machine can run the comparison, and a closed head there rests on a receipt."""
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
    position: dict[str, Any] | None = None
    standing: str = BEHIND
    why_behind: list[str] = []
    if record is not None:
        position = absence_position(root, record)
        notes.extend(_position_notes(record, position))
        standing, why_behind, residue = absence_standing(root, record, position)
        notes.extend(_standing_notes(standing, why_behind, residue))
        if _changed_since(root, record["commit"]) == [PAPER_STAMP] and not position["untracked_public_files"]:
            notes.append(STAMP_ALONE_NOTE)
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
    # A receipt governs while it is CURRENT. A STALE one covers its commit and not this tree: it
    # no longer excuses either requirement below (docs/PRIVACY-CLOSE-ATTACKS.md, "A receipt in
    # the tree"). Before, any receipt in the tree, however far behind, made both ask nothing.
    here = _private_reasons(root) if (require_absence_of_tree or require_absence_of_close) and state != "CURRENT" else []
    if require_absence_of_tree:
        if state == "CURRENT":
            notes.append("--require-absence-of-tree: a receipt is in the tree, is CURRENT and governs; nothing is asked of the absence record")
        elif here:
            findings.extend(f"--require-absence-of-tree: {reason}" for reason in here)
        elif state == "STALE" and position is None:
            findings.append(
                "--require-absence-of-tree: the receipt in the tree is STALE and no valid absence record is placed in this history: nothing "
                "dated says what was searched after the receipt's commit; take one with `make privacy-record-absence`, or a new receipt"
            )
        elif position is None:
            findings.append("--require-absence-of-tree: no valid absence record is placed in this history; take one with `make privacy-record-absence`")
        elif not position["schema_is_this_scripts"]:
            findings.append(
                f"--require-absence-of-tree: the absence record is of schema `{record['schema'] if record else ''}`, not `{ABSENCE_SCHEMA}`: "
                "the controls on a merged history were not run for it; retake it with `make privacy-record-absence` and commit it alone"
            )
        elif not position["of_this_tree"]:
            findings.append(
                f"--require-absence-of-tree: the absence record is behind this tree ({position['paths_changed']} public path(s), "
                f"{position['commits_since']} commit(s), {position['merges_since']} merge(s), {position['blobs_since']} blob(s), "
                f"{position['untracked_public_files']} untracked file(s)); "
                "retake it with `make privacy-record-absence` and commit it alone"
                + (
                    ". What it is behind by is close residue only: this requirement holds between the record's commit and the stamp, "
                    "and `--require-absence-of-close` is the one a closed head can meet"
                    if standing == CLOSE_RESIDUE_ONLY
                    else ""
                )
            )
    if require_absence_of_close:
        flag = "--require-absence-of-close"
        stale: list[str] | None = None
        if state == "STALE":
            stale = receipt_behind_reasons(root, json.loads((root / pc.RECEIPT).read_text(encoding="utf-8")))
        if state == "CURRENT":
            notes.append(f"{flag}: a receipt is in the tree, is CURRENT and governs; nothing is asked of the absence record")
        elif here:
            findings.extend(f"{flag}: {reason}" for reason in here)
        elif stale is not None and not stale:
            findings.extend(_close_search(root, flag, history))
            if not findings:
                notes.append(
                    f"{flag}: the receipt is STALE by close residue only (its own commit, then commits that change only what a close writes); this run's privacy gate (history required) and canary search found nothing in this tree and history. "
                    "The comparison is of the receipt's commit; the residue was compared with nothing"
                )
        elif stale is not None and position is None:
            findings.extend(f"{flag}: the receipt in the tree is STALE by more than a close writes: {reason}" for reason in stale)
            findings.append(f"{flag}: no valid absence record stands for what came after the receipt; take a new receipt (`make privacy-attest`), or `make privacy-record-absence`")
        elif position is None:
            findings.append(f"{flag}: no valid absence record is placed in this history; take one with `make privacy-record-absence`")
        elif stale is not None and not pc._git_ok(root, "merge-base", "--is-ancestor", json.loads((root / pc.RECEIPT).read_text(encoding="utf-8"))["commit"], record["commit"] if record else "HEAD"):
            findings.append(f"{flag}: the receipt in the tree is STALE and the absence record is of a commit that does not include the receipt's: neither covers this head")
        elif not position["schema_is_this_scripts"]:
            findings.append(
                f"{flag}: the absence record is of schema `{record['schema'] if record else ''}`, not `{ABSENCE_SCHEMA}`; "
                "retake it with `make privacy-record-absence` and commit it alone"
            )
        elif standing == BEHIND:
            findings.extend(f"{flag}: the absence record is behind this tree by more than a close writes: {reason}" for reason in why_behind)
            findings.append(f"{flag}: retake the record with `make privacy-record-absence`, commit it alone, then the stamp and the close again")
        elif position["carried_alone_on_its_commit"] is not True:
            findings.append(f"{flag}: the record is not committed alone on top of the commit it names; a closed head carries it so")
        elif private_exists(root):
            # D209. `record_absence` refuses to write on a machine that holds the directory, and the
            # same reason holds for resting a closed head on a record here: the gate and the canary
            # search this branch runs below would stand in for a comparison this machine can run.
            findings.append(
                f"{flag}: {PRIVATE_DIR} exists on this machine. The absence record is another machine's statement that it could not "
                "compare, and this run's search of the close residue would stand in for a comparison this machine can run: "
                "run `make privacy-attest`, whose receipt then governs"
            )
        elif not history:
            findings.append(f"{flag}: the reachable blobs were not searched (--no-history); the close residue is searched by this run or by none")
        else:
            findings.extend(_close_search(root, flag, history))
            if not findings:
                notes.append(
                    f"{flag}: the record is {standing}; this run's privacy gate (history required) and canary search found nothing "
                    "in this tree and history, the close residue and every commit's message and identity included. No content comparison ran"
                    + (". The receipt in the tree is STALE: its comparison stops at its commit, and nothing after it was compared" if stale is not None else "")
                )
    return state, findings, notes


def _close_search(root: Path, flag: str, history: bool) -> list[str]:
    """What `--require-absence-of-close` runs on the tree it is read in, once the standing
    allows a close: the clone's local state and environment, the privacy gate with history,
    and the canary search of what no blob holds (commit and tag objects, ref and path names).
    The blob search is `status`'s own and has already run."""
    if not history:
        return [f"{flag}: the reachable blobs were not searched (--no-history); the close residue is searched by this run or by none"]
    out = [f"{flag}: this clone cannot answer for a closed head: {reason}" for reason in close_clone_reasons(root)]
    gate, _ = privacy_gate.run(root, require_history=True)
    out.extend(f"{flag}: the privacy gate on this tree: {finding}" for finding in gate)
    out.extend(f"{flag}: {finding}" for finding in scan_commit_text(root))
    out.extend(f"{flag}: {finding}" for finding in scan_names(root))
    return out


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
    if isinstance(parsed, dict) and str(parsed.get("schema", "")).startswith(ABSENCE_SCHEMA_PREFIX):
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


def _refused_saying(call: Any, phrase: str, said: list[str]) -> bool:
    """True when `call` raises ReceiptError and the message carries `phrase`: the refusal is
    the one the control is about, not another that happened to fire first."""
    try:
        call()
    except ReceiptError as exc:
        said.append(str(exc))
        return phrase in str(exc)
    except GateError as exc:
        said.append(str(exc))
    return False


def _scratch_repo(base: Path, name: str = "operator") -> Path:
    root = base / name
    (root / "docs").mkdir(parents=True)
    (root / "scripts").mkdir()
    pc._st_git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("docs/private/\n")
    (root / "README.md").write_text("A public sentence that has nothing to do with any private file at all.\n")
    (root / "docs" / "INDEX.md").write_text("A public document, so that a clone has a docs directory to write into.\n")
    for tool in (*ABSENCE_TOOLS, *pc.TOOL_DEPENDENCIES):
        shutil.copy(_REPO_ROOT / tool, root / tool)
    pc._st_git(root, "add", "-A")
    pc._st_git(root, "commit", "-q", "-m", "init")
    return root


def _scratch_commit(root: Path, name: str, text: str) -> None:
    (root / "docs" / name).write_text(text + "\n")
    pc._st_git(root, "add", "-A")
    pc._st_git(root, "commit", "-q", "-m", f"add {name}")


def merge_controls(base: Path, sentence: str, said: list[str]) -> dict[str, bool]:  # noqa: PLR0915
    """The protocol on a history with merges. `main` and two branches, `side-a` and `side-b`,
    each gain a commit after a common first one; the operator takes a receipt on each branch
    tip; the clone merges the branches one after the other. What is required: a receipt or a
    record of a branch not yet merged is refused; a record taken before a merge is behind
    after it; a receipt from before a merge is placed and is STALE, never CURRENT; a receipt of
    the other branch may not replace it; a receipt of the merged head may, and is CURRENT."""
    filled = dict.fromkeys(CONTROL_KEYS, True)
    out: dict[str, bool] = {}
    operator = _scratch_repo(base, "merge-operator")
    pc._st_git(operator, "branch", "side-a")
    pc._st_git(operator, "branch", "side-b")
    for branch, name in (("side-a", "A.md"), ("side-b", "B.md"), ("main", "C.md")):
        pc._st_git(operator, "checkout", "-q", branch)
        _scratch_commit(operator, name, f"A public sentence that only the branch {branch} adds, of forty characters and more.")
    clone = base / "merge-clone"
    subprocess.run(["git", "clone", "-q", str(operator), str(clone)], check=True, capture_output=True, env={**os.environ, **pc._ST_ENV})

    # The clone, on main: a record of this tree passes the requirement that it be of this tree.
    record, findings = record_absence(clone, controls=filled)
    said.extend(findings)
    if record is None:
        return out
    (clone / ABSENCE).write_text(render(record))
    state, problems, notes = status(clone, history=True, require_current=False, require_absence_of_tree=True)
    said.extend([*problems, *notes])
    out["absence_of_this_tree_accepted_where_required"] = state == "ABSENCE-RECORDED" and not problems and absence_position(clone, record)["of_this_tree"]
    (clone / ABSENCE).unlink()

    # A record taken on side-a, offered to main before main includes side-a.
    pc._st_git(clone, "checkout", "-q", "--detach", "origin/side-a")
    side, findings = record_absence(clone, controls=filled)
    said.extend(findings)
    pc._st_git(clone, "checkout", "-q", "main")
    if side is not None:
        (clone / ABSENCE).write_text(render(side))
        state, problems, _ = status(clone, history=True, require_current=False)
        said.extend(problems)
        out["absence_from_unmerged_branch_refused"] = state == "UNATTESTED" and any("invalid absence record" in p and "not an ancestor of HEAD" in p for p in problems)
    (clone / ABSENCE).write_text(render(record))

    # The operator takes a receipt on each branch tip.
    (operator / "docs" / "private").mkdir()
    (operator / "docs" / "private" / "note.md").write_text(f"# note\n\n{sentence}\n")
    outbox = base / "merge-outbox"
    outbox.mkdir()
    for branch in ("side-a", "side-b"):
        pc._st_git(operator, "checkout", "-q", branch)
        receipt, findings = pc.attest(operator)
        said.extend(findings)
        if receipt is None:
            return out
        (outbox / f"{branch}.json").write_text(pc.render(receipt))
    pc._st_git(operator, "checkout", "-q", "main")
    target = clone / pc.RECEIPT

    out["unmerged_branch_receipt_refused"] = (
        _refused_saying(lambda: import_receipt(clone, outbox / "side-a.json"), "not an ancestor of HEAD", said) and not target.exists()
    )

    # main takes side-a in. The record of main before the merge is valid and behind.
    pc._st_git(clone, "merge", "-q", "--no-ff", "-m", "merge side-a", "origin/side-a")
    state, plain, _ = status(clone, history=True, require_current=False)
    _, problems, _ = status(clone, history=True, require_current=False, require_absence_of_tree=True)
    said.extend([*plain, *problems])
    pos = absence_position(clone, record)
    out["absence_behind_after_merge_refused_where_required"] = (
        state == "ABSENCE-RECORDED" and not plain and not pos["of_this_tree"] and pos["merges_since"] == 1
        and pos["paths_changed"] >= 1 and pos["blobs_since"] >= 1
        and len(problems) == 1 and "--require-absence-of-tree" in problems[0]
    )

    # The receipt of side-a's tip is now of an ancestor: placed, STALE, and never CURRENT.
    try:
        import_receipt(clone, outbox / "side-a.json")
        state, problems, notes = status(clone, history=True, require_current=True)
        said.extend([*problems, *notes])
        out["receipt_from_before_merge_never_current"] = (
            state == "STALE" and len(problems) == 1 and "--require-current" in problems[0] and any("changed since the receipt" in n for n in notes)
        )
    except (GateError, ReceiptError) as exc:
        said.append(str(exc))
        return out
    placed = target.read_text()

    # main takes side-b in. The receipt of side-b's tip does not include side-a's.
    pc._st_git(clone, "merge", "-q", "--no-ff", "-m", "merge side-b", "origin/side-b")
    out["sibling_branch_receipt_refused_after_merge"] = (
        _refused_saying(lambda: import_receipt(clone, outbox / "side-b.json"), "roll the comparison back", said) and target.read_text() == placed
    )

    # The operator takes the merged main and a receipt of it; that one replaces side-a's.
    pc._st_git(operator, "fetch", "-q", str(clone), "main")
    pc._st_git(operator, "merge", "-q", "--ff-only", "FETCH_HEAD")
    merged, findings = pc.attest(operator)
    said.extend(findings)
    if merged is not None:
        (outbox / "merged.json").write_text(pc.render(merged))
        try:
            import_receipt(clone, outbox / "merged.json")
            state, problems, notes = status(clone, history=True, require_current=True, require_absence_of_tree=True)
            said.extend([*problems, *notes])
            out["merged_head_receipt_imported"] = state == "CURRENT" and not problems and target.read_text() == pc.render(merged)
        except (GateError, ReceiptError) as exc:
            said.append(str(exc))
    return out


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
        out.update(merge_controls(base, sentence, said))
        printed = "\n".join(said).lower()
        out["no_content_printed"] = nonce not in printed
    return {name: bool(out.get(name)) for name in CONTROL_KEYS}


# --- the controls of the close order -------------------------------------------------------------


def _close_write(root: Path, files: dict[str, str], message: str) -> str:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    pc._st_git(root, "add", "-A")
    pc._st_git(root, "commit", "-q", "-m", message)
    return pc._git(root, "rev-parse", "HEAD").strip()


def _close_handoff(block: str, prose: str = "A paragraph of the handoff that a person wrote and no close rewrites.") -> str:
    return f"# Handoff\n\n{CLOSE_STATUS_BEGIN}\n{block}\n{CLOSE_STATUS_END}\n\n{prose}\n"


def _close_stamp(rev: str, other: str = "kept") -> str:
    return f"\\newcommand{{\\vernierGitRev}}{{{rev}}}\n\\newcommand{{\\vernierBuilt}}{{{other}}}\n"


def _close_stamp_here(root: Path, other: str = "kept") -> str:
    """The stamp `make paper-tables` would write on the scratch head: it names the content commit."""
    return _close_stamp(content_commit(root, "HEAD")[:12], other)


def close_controls() -> dict[str, bool]:  # noqa: PLR0915
    """The close order in one scratch clone that never has a `docs/private/`: nothing private is
    simulated here, only public histories. A record is taken and committed alone; a stamp, a
    run record with the handoff's block, and a second stamp follow, as a close makes them. That
    head must pass `--require-absence-of-close`, fail `--require-absence-of-tree` and fail
    `--require-current`. Then, each from that head and undone after: one more commit, edit or
    file that no close writes, each of which must be refused with its reason. The last
    group are attacks that passed the rule as first written (docs/PRIVACY-CLOSE-ATTACKS.md)."""
    filled = dict.fromkeys(CONTROL_KEYS, True)
    flag = "--require-absence-of-close"
    said: list[str] = []
    out: dict[str, bool] = {}
    with tempfile.TemporaryDirectory(prefix="privacy-close-controls-") as tmp:
        root = _scratch_repo(Path(tmp), "close-clone")
        _close_write(
            root,
            {
                CLOSE_RUN_RECORD[0]: '{"runs": []}\n',
                CLOSE_RUN_RECORD[1]: "No run is recorded in this scratch history yet.\n",
                CLOSE_HANDOFF: _close_handoff("The run record names no head."),
                CLOSE_STAMP: _close_stamp("none"),
            },
            "the files a close writes",
        )
        record, findings = record_absence(root, controls=filled)
        said.extend(findings)
        if record is None:
            return dict.fromkeys(CLOSE_CONTROL_KEYS, False)
        of = record["commit"]
        _close_write(root, {ABSENCE: render(record)}, "absence record")

        def ask(**require: bool) -> tuple[str, list[str], list[str]]:
            state, problems, notes = status(root, history=True, require_current=require.get("current", False), require_absence_of_tree=require.get("tree", False), require_absence_of_close=require.get("close", True))
            said.extend([*problems, *notes])
            return state, problems, notes

        def refused(phrase: str) -> bool:
            state, problems, notes = ask()
            return (
                state == "ABSENCE-RECORDED" and any(flag in p and phrase in p for p in problems)
                and not any("found nothing" in n for n in notes)
            )

        def back(to: str) -> None:
            pc._st_git(root, "reset", "-q", "--hard", to)
            pc._st_git(root, "clean", "-q", "-fd")

        state, problems, _ = ask()
        out["close_record_of_tree_accepted"] = state == "ABSENCE-RECORDED" and not problems and absence_position(root, record)["of_this_tree"]

        # What a close makes: the stamp, the push (not modelled), the run record, the stamp.
        _close_write(root, {CLOSE_STAMP: _close_stamp_here(root)}, "stamp")
        _close_write(
            root,
            {
                CLOSE_RUN_RECORD[0]: '{"runs": [{"conclusion": "success"}]}\n',
                CLOSE_RUN_RECORD[1]: "One run is recorded in this scratch history, and it concluded success.\n",
                CLOSE_HANDOFF: _close_handoff("The run record names the pushed head."),
            },
            "run record",
        )
        closed = _close_write(root, {CLOSE_STAMP: _close_stamp_here(root)}, "stamp")
        closed_stamp = (root / CLOSE_STAMP).read_text()
        pos = absence_position(root, record)
        standing, _, residue = absence_standing(root, record, pos)
        state, problems, notes = ask()
        out["close_residue_accepted_where_required"] = (
            state == "ABSENCE-RECORDED" and not problems and not pos["of_this_tree"] and standing == CLOSE_RESIDUE_ONLY
            and residue["paths"] == sorted(CLOSE_RESIDUE) and residue["commits_after_the_records_own"] == 3
            and any(flag in n and "found nothing" in n and "No content comparison ran" in n for n in notes)
        )
        state, problems, _ = ask(tree=True, close=False)
        out["close_residue_refused_by_fresh"] = (
            state == "ABSENCE-RECORDED" and len(problems) == 1 and "--require-absence-of-tree" in problems[0] and "close residue only" in problems[0]
        )
        state, problems, _ = ask(current=True)
        out["close_residue_never_current"] = state == "ABSENCE-RECORDED" and len(problems) == 1 and "--require-current" in problems[0]

        _close_write(root, {CLOSE_HANDOFF: _close_handoff("The run record names the pushed head.", "A paragraph somebody rewrote after the record was taken, in prose.")}, "handoff prose")
        out["close_handoff_prose_outside_block_refused"] = refused("outside its ci-runs-status block")
        back(closed)

        _close_write(root, {CLOSE_STAMP: _close_stamp_here(root, "changed")}, "stamp, and another line of it")
        out["close_stamp_beyond_revision_line_refused"] = refused("in more than its revision line")
        back(closed)

        _close_write(root, {"docs/LATER.md": "A public document that entered after the record's search and is no part of a close.\n"}, "a later document")
        out["close_non_residue_path_refused"] = refused("no close writes")
        back(closed)

        _close_write(root, {"docs/BRIEFLY.md": "A public document one commit adds and the next removes, so no end tree shows it.\n"}, "added")
        (root / "docs" / "BRIEFLY.md").unlink()
        _close_write(root, {}, "removed")
        out["close_path_added_and_removed_refused"] = "docs/BRIEFLY.md" not in _changed_since(root, of) and refused("no close writes")
        back(closed)

        # A merge whose two sides each change only a file a close writes.
        pc._st_git(root, "checkout", "-q", "-b", "side")
        _close_write(root, {CLOSE_RUN_RECORD[1]: "One run is recorded in this scratch history; a side branch says so differently.\n"}, "side")
        pc._st_git(root, "checkout", "-q", "main")
        _close_write(root, {CLOSE_RUN_RECORD[0]: '{"runs": [{"conclusion": "success"}, {"conclusion": "success"}]}\n'}, "run record on main")
        pc._st_git(root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        out["close_merge_after_record_refused"] = refused("is a merge")
        back(closed)
        pc._st_git(root, "branch", "-q", "-D", "side")

        (root / CLOSE_RUN_RECORD[1]).write_text("An edit to the rendered run record that no commit holds.\n")
        out["close_uncommitted_residue_edit_refused"] = refused("differ from HEAD")
        back(closed)

        (root / "docs" / "UNTRACKED.md").write_text("A public file in the work tree that git does not track or ignore.\n")
        out["close_untracked_file_refused"] = refused("untracked public file")
        back(closed)

        # The record committed together with the stamp, on top of the commit it names.
        back(of)
        _close_write(root, {ABSENCE: render(record), CLOSE_STAMP: _close_stamp_here(root)}, "absence record and stamp")
        out["close_record_not_carried_alone_refused"] = refused("not a commit of the record alone")
        back(closed)

        # A canary-shaped token in a file a close writes: this run's search reads the residue.
        _close_write(root, {CLOSE_RUN_RECORD[1]: f"A rendered run record that carries {pc.new_canary()} in a line.\n"}, "run record with a canary")
        pos = absence_position(root, record)
        state, problems, notes = ask()
        out["close_canary_in_residue_refused"] = (
            absence_standing(root, record, pos)[0] == CLOSE_RESIDUE_ONLY and any("canary in public file" in p for p in problems)
            and not any("found nothing" in n for n in notes)
        )
        back(closed)

        # --- what passed the rule as first written. Each is one commit or one piece of local
        # state on the closed head, built from public text only, and undone after.
        (root / CLOSE_RUN_RECORD[1]).unlink()
        os.symlink("INDEX.md", root / CLOSE_RUN_RECORD[1])
        _close_write(root, {}, "the rendered run record becomes a link")
        out["close_residue_not_regular_file_refused"] = refused("other than a regular file")
        back(closed)

        (root / CLOSE_RUN_RECORD[1]).write_bytes(b"A rendered run record with bytes that are not text: \xff\xfe\x00\n")
        _close_write(root, {}, "run record, not text")
        out["close_residue_binary_refused"] = refused("not UTF-8 text")
        back(closed)

        _close_write(root, {CLOSE_RUN_RECORD[0]: "A sentence where the run record's JSON object was.\n"}, "run record, a sentence")
        out["close_run_record_not_json_refused"] = refused("other than one JSON object")
        back(closed)

        doubled = _close_handoff("The run record names the pushed head.").replace(
            CLOSE_STATUS_END, f"{CLOSE_STATUS_END}{CLOSE_STATUS_BEGIN}\nA second block, which the pattern removes with the first.\n{CLOSE_STATUS_END}"
        )
        _close_write(root, {CLOSE_HANDOFF: doubled}, "handoff, a second block")
        out["close_second_status_block_refused"] = _outside(_CLOSE_STATUS_BLOCK, doubled.encode()) == _outside(
            _CLOSE_STATUS_BLOCK, _close_handoff("The run record names the pushed head.").encode()
        ) and refused("exactly one ci-runs-status block")
        back(closed)

        first_line, rest = closed_stamp.split("\n", 1)
        _close_write(root, {CLOSE_STAMP: f"{first_line}\\newcommand{{\\vernierGitRev}}{{a second line the pattern removes}}\n{rest}"}, "stamp, a second revision line")
        out["close_second_revision_line_refused"] = refused("exactly one revision line")
        back(closed)

        _close_write(root, {CLOSE_STAMP: _close_stamp("a sentence typed where the commit id goes")}, "stamp, typed")
        typed = refused("not a commit id")
        back(closed)
        _close_write(root, {CLOSE_STAMP: _close_stamp(of[:12])}, "stamp, of the record's commit")
        out["close_stamp_not_content_commit_refused"] = typed and refused("does not name the content commit")
        back(closed)

        _close_write(
            root,
            # The same content commit, cut longer, so that the stamp changes and its value is still right.
            {CLOSE_RUN_RECORD[1]: "One run is recorded in this scratch history, said again.\n", CLOSE_STAMP: _close_stamp(content_commit(root, "HEAD")[:16])},
            "run record and stamp together",
        )
        out["close_stamp_with_run_record_refused"] = refused("a close commits the stamp alone")
        back(closed)

        pc._st_git(root, "commit", "-q", "--allow-empty", "-m", "a commit that changes no path")
        out["close_empty_commit_refused"] = refused("changes no path")
        back(closed)

        pc._st_git(root, "update-index", "--assume-unchanged", "README.md")
        (root / "README.md").write_text("An edit to a tracked file that git was told not to look at.\n")
        hidden = not pc._git(root, "status", "--porcelain").strip() and refused("assume-unchanged or skip-worktree")
        pc._st_git(root, "update-index", "--no-assume-unchanged", "README.md")
        back(closed)
        out["close_hidden_index_flag_refused"] = hidden

        # A merge of a side that changes only a residue file, then shown to this clone as a
        # commit with one parent by a replace ref: the history rule alone sees no merge.
        pc._st_git(root, "checkout", "-q", "-b", "side")
        _close_write(root, {CLOSE_RUN_RECORD[1]: "One run is recorded in this scratch history; a side branch says so differently.\n"}, "side")
        pc._st_git(root, "checkout", "-q", "main")
        _close_write(root, {CLOSE_RUN_RECORD[0]: '{"runs": [{"conclusion": "success"}, {"conclusion": "success"}]}\n'}, "run record on main")
        first_parent = pc._git(root, "rev-parse", "HEAD").strip()
        pc._st_git(root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        merge = pc._git(root, "rev-parse", "HEAD").strip()
        env = {**os.environ, **pc._ST_ENV}
        flat = subprocess.run(
            ["git", "-C", str(root), "commit-tree", f"{merge}^{{tree}}", "-p", first_parent, "-m", "the merge, with one parent"],
            check=True, capture_output=True, text=True, env=env,
        ).stdout.strip()
        pc._st_git(root, "replace", merge, flat)
        hides = close_residue(root, record)["holds"]
        out["close_replace_ref_refused"] = hides and refused("replace ref")
        pc._st_git(root, "replace", "-d", merge)
        back(closed)
        pc._st_git(root, "branch", "-q", "-D", "side")

        # A canary-shaped token in the message of a commit of the close: no blob holds it.
        pc._st_git(root, "commit", "-q", "--amend", "-m", f"stamp {pc.new_canary()}")
        pos = absence_position(root, record)
        state, problems, notes = ask()
        out["close_canary_in_commit_message_refused"] = (
            absence_standing(root, record, pos)[0] == CLOSE_RESIDUE_ONLY and pc.scan_canaries(root, history=True)[0] == []
            and any("canary in the message or identity of commit" in p for p in problems) and not any("found nothing" in n for n in notes)
        )
    return {name: bool(out.get(name)) for name in CLOSE_CONTROL_KEYS}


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
    p_status.add_argument(
        "--require-absence-of-tree", action="store_true",
        help="with no receipt in the tree, fail unless a valid absence record is of this tree (no public path changed since its commit); it stays an absence record",
    )
    p_status.add_argument(
        "--require-absence-of-close", action="store_true",
        help="with no receipt in the tree, fail unless a valid absence record, committed alone, is of this tree or behind it only by what a close "
        "writes (the run record, the handoff's status block, the stamp's revision line; no merge), and this run's gate and canary search find nothing",
    )
    p_status.add_argument("--no-history", action="store_true", help="do not search reachable blobs for canaries")
    sub.add_parser("close-plan", help="any clone, offline, writes nothing: where the absence record stands in the close order, and the next step")
    sub.add_parser("controls", help="any clone: show each refusal of the protocol firing in scratch repositories")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.command == "controls":
            held = {**protocol_controls(), **close_controls()}
            for name, ok in sorted(held.items()):
                print(f"privacy-receipt: control {name}: {'held' if ok else 'FAILED'}")
            return 0 if all(held.values()) else 1
        if args.command == "close-plan":
            code, lines = close_plan(root)
            for line in lines:
                print(f"privacy-receipt: {line}")
            return code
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
        state, findings, notes = status(
            root, history=not args.no_history, require_current=args.require_current, require_absence_of_tree=args.require_absence_of_tree,
            require_absence_of_close=args.require_absence_of_close,
        )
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
