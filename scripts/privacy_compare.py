"""Operator-local privacy comparison, and the receipt and canaries a machine without
`docs/private/` can check (`docs/PRIVACY-COMPARE.md`).

`scripts/privacy_gate.py` compares private text with the public tree only where `docs/private/`
exists. On CI and on any other clone that comparison has nothing to compare. This script does
not move the private text to those machines. It moves two things the other way:

* a **receipt** (`docs/PRIVACY-COMPARE.json`): written on the operator's machine by `attest`
  after a comparison that found nothing, bound to the commit it compared. Its schema admits
  integers, booleans, digests of public objects and two keyed commitments, and no free text.
  `check` on any clone holds it to the commit it names and says which public files changed
  since and are therefore uncompared.
* **canaries**: `plant` writes random tokens of a fixed shape into `docs/private/`. The shape is
  public, the tokens are not derived from private text, and `check` on any clone refuses a tree,
  a release tree or a reachable blob that carries one.

The receipt is an attestation by whoever holds `docs/private/`. A clone without it cannot tell
an honest receipt from a typed one; the keyed commitment lets the operator's machine tell.

    python3 scripts/privacy_compare.py plant [--per-file]   # operator: write canaries
    python3 scripts/privacy_compare.py attest               # operator: compare, write the receipt
    python3 scripts/privacy_compare.py check [--require-current] [--no-history]
    python3 scripts/privacy_compare.py scan-tree DIR        # a download of what was published

`attest` never prints or writes private content: a match is reported as the public location
that carries it plus a 12-hex digest, as the gate does.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import privacy_gate  # noqa: E402
import secret_scan  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = "vernier.privacy-compare/1"
RECEIPT = "docs/PRIVACY-COMPARE.json"
PRIVATE_DIR = privacy_gate.PRIVATE_DIR
KEY_FILE = f"{PRIVATE_DIR}/.privacy-compare-key"
CANARY_FILE = f"{PRIVATE_DIR}/.vernier-canary"
TOOLS = ("scripts/privacy_compare.py", "scripts/privacy_gate.py", "scripts/secret_scan.py")
# Implementation dependencies the copied tools need in order to run in a scratch operator.
# They are not standalone protocol scripts, so a receipt does not hash them separately: the
# commit a receipt or absence record names already binds their bytes there, and a later edit
# is a changed public path in the record's position.
TOOL_DEPENDENCIES = ("scripts/validation_log_zip.py",)

# The canary shape. Public by design: a token is 128 random bits and says nothing about the
# file it sits in. No file in this repository may contain a string of this shape; tests and
# the self-test build theirs at run time.
CANARY_PREFIX = "vernier-private-canary-"
CANARY_RE = re.compile(rb"vernier-private-canary-[0-9a-f]{32}")
CANARY_SUFFIXES = (".md", ".txt")

# A run of this many consecutive words of a private file, found anywhere in a public file with
# line breaks, case and punctuation ignored. The gate's whole-line rule misses a reflowed or
# partly quoted sentence; this does not. A receipt taken with a longer window is refused.
SHINGLE_WORDS = 8
SHINGLE_WORDS_MAX = 12
_WORD = re.compile(r"[^\W_]+")

_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")

GateError = privacy_gate.GateError


class ReceiptError(Exception):
    """The receipt is not one `attest` could have written for this history."""


# --- git -----------------------------------------------------------------------------------------


def _git(root: Path, *args: str, check: bool = True) -> str:
    return privacy_gate._git(root, *args, check=check).stdout


def _git_ok(root: Path, *args: str) -> bool:
    return privacy_gate._git(root, *args, check=False).returncode == 0


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _blob_at(root: Path, commit: str, path: str) -> bytes | None:
    proc = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{path}"], capture_output=True, check=False)
    return proc.stdout if proc.returncode == 0 else None


def _commit_blob_count(root: Path, commit: str) -> int:
    return _count_blobs(root, _git(root, "rev-list", "--objects", commit).splitlines())


def _count_blobs(root: Path, rev_list_lines: list[str]) -> int:
    shas = "\n".join(line.split(" ", 1)[0] for line in rev_list_lines) + "\n"
    proc = subprocess.run(
        ["git", "-C", str(root), "cat-file", "--batch-check=%(objecttype)"],
        input=shas, capture_output=True, text=True, check=True,
    )
    return sum(1 for kind in proc.stdout.splitlines() if kind == "blob")


# --- the comparison ------------------------------------------------------------------------------


def _words_by_line(text: str) -> tuple[list[str], list[int]]:
    words: list[str] = []
    lines: list[int] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        for word in _WORD.findall(raw.lower()):
            words.append(word)
            lines.append(number)
    return words, lines


def _shingles(words: list[str], k: int) -> Iterator[tuple[int, str]]:
    for i in range(len(words) - k + 1):
        joined = " ".join(words[i : i + k])
        if len(joined) >= privacy_gate.MIN_LEAK_CHARS:
            yield i, joined


def _private_texts(root: Path) -> list[str]:
    texts = []
    private = root / PRIVATE_DIR
    for path in sorted(p for p in private.rglob("*") if p.is_file()) if private.is_dir() else []:
        try:
            texts.append(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, OSError):
            continue
    return texts


def private_shingles(root: Path, k: int) -> set[str]:
    out: set[str] = set()
    for text in _private_texts(root):
        out.update(s for _, s in _shingles(_words_by_line(text)[0], k))
    return out


def _digest(text: str) -> str:
    return _sha256(text.encode())[:12]


def match_text(text: str, where: str, lines: dict[str, str], shingles: set[str], k: int) -> list[str]:
    """Findings for one public text: whole private lines (exact), then word runs. One finding
    per public line and kind. Never carries the matched text."""
    findings = []
    for number, raw in enumerate(text.splitlines(), start=1):
        norm = privacy_gate._normalise(raw)
        if len(norm) >= privacy_gate.MIN_LEAK_CHARS and norm in lines:
            findings.append(f"private line in {where}:{number} (line digest {lines[norm]})")
    if shingles:
        words, at = _words_by_line(text)
        seen: set[int] = set()
        for i, joined in _shingles(words, k):
            if joined in shingles and at[i] not in seen:
                seen.add(at[i])
                findings.append(f"private word run in {where}:{at[i]} (run digest {_digest(joined)})")
    return findings


def compare_worktree(root: Path, k: int) -> tuple[list[str], list[str], int]:
    """(the gate's own content findings, word-run findings, public files read)."""
    gate = privacy_gate.check_content_leak(root)
    shingles = private_shingles(root, k)
    runs: list[str] = []
    files = privacy_gate._public_files(root)
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        runs.extend(match_text(text, str(path.relative_to(root)), {}, shingles, k))
    return gate, runs, len(files)


def compare_history(root: Path, k: int) -> tuple[list[str], int]:
    """Every blob any ref reaches, against private lines and word runs. A private sentence that
    was committed to a public file and later removed is still published; the gate's content
    check reads the work tree only."""
    lines = privacy_gate._private_lines(root)
    shingles = private_shingles(root, k)
    blobs = secret_scan._history_blobs(root)
    findings: list[str] = []
    n = 0
    for sha, data in secret_scan._cat_blobs(root, blobs):
        n += 1
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        findings.extend(match_text(text, f"blob {sha[:12]} ({blobs[sha]})", lines, shingles, k))
    return findings, n


# --- canaries ------------------------------------------------------------------------------------


def new_canary() -> str:
    return CANARY_PREFIX + secrets.token_hex(16)


def _canary_files(root: Path) -> list[Path]:
    private = root / PRIVATE_DIR
    return sorted(p for p in private.rglob("*") if p.is_file() and p.suffix in CANARY_SUFFIXES)


def plant(root: Path, *, per_file: bool) -> list[str]:
    """Write canaries under docs/private/. Refuses where the directory is absent (this is not
    the operator's machine) or not ignored. Returns what it did, without names or content."""
    private = root / PRIVATE_DIR
    if not private.is_dir():
        raise GateError(f"{PRIVATE_DIR}/ is absent: canaries are planted on the machine that holds it")
    missing = privacy_gate.check_ignore_rule(root)
    if missing:
        raise GateError("; ".join(missing))
    done = []
    marker = root / CANARY_FILE
    if marker.is_file() and CANARY_RE.search(marker.read_bytes()):
        done.append("directory canary already present")
    else:
        marker.write_text(new_canary() + "\n", encoding="utf-8")
        done.append("directory canary written")
    if per_file:
        added = 0
        for path in _canary_files(root):
            data = path.read_bytes()
            if CANARY_RE.search(data):
                continue
            sep = b"" if data.endswith(b"\n") or not data else b"\n"
            path.write_bytes(data + sep + f"\n<!-- {new_canary()} -->\n".encode())
            added += 1
        done.append(f"per-file canary appended to {added} file(s)")
    return done


def canary_state(root: Path) -> tuple[bool, bool]:
    """(directory canary present, every .md/.txt under docs/private/ carries one)."""
    marker = root / CANARY_FILE
    directory = marker.is_file() and CANARY_RE.search(marker.read_bytes()) is not None
    files = _canary_files(root)
    return directory, bool(files) and all(CANARY_RE.search(p.read_bytes()) for p in files)


def scan_canaries(root: Path, *, history: bool) -> tuple[list[str], int]:
    """A canary-shaped string in a tracked file, a release tree or (with `history`) any reachable
    blob. Bytes are searched, so a binary that embeds the token is seen too. The token is
    reported by digest."""
    findings = []
    for path in privacy_gate._public_files(root):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        for match in CANARY_RE.finditer(data):
            line = data.count(b"\n", 0, match.start()) + 1
            findings.append(f"canary in public file: {path.relative_to(root)}:{line} (token digest {_sha256(match.group())[:12]})")
    n = 0
    if history:
        blobs = secret_scan._history_blobs(root)
        for sha, data in secret_scan._cat_blobs(root, blobs):
            n += 1
            for match in CANARY_RE.finditer(data):
                findings.append(f"canary in history: blob {sha[:12]} ({blobs[sha]}) (token digest {_sha256(match.group())[:12]})")
    return findings, n


def scan_tree(root: Path, target: Path, k: int = SHINGLE_WORDS) -> tuple[list[str], list[str]]:
    """(findings, notes) for a directory that need not be a git checkout: a download of what was
    published, an unpacked archive, a build output. Every file's bytes are searched for a canary.
    Where this machine holds docs/private/, every UTF-8 file is also compared with it by whole
    lines and word runs. Nothing is written and no private text is printed."""
    target = target.resolve()
    if not target.is_dir():
        raise GateError(f"{target} is not a directory")
    private = (root / PRIVATE_DIR).resolve()
    if target == private or private in target.parents:
        raise GateError(f"{target} is inside {PRIVATE_DIR}/: there is nothing public to scan")
    lines = privacy_gate._private_lines(root)
    shingles = private_shingles(root, k) if lines else set()
    findings: list[str] = []
    n = 0
    for path in sorted(p for p in target.rglob("*") if p.is_file() and not p.is_symlink()):
        rel = path.relative_to(target)
        if ".git" in rel.parts or "node_modules" in rel.parts or private in path.parents:
            continue
        try:
            data = path.read_bytes()
        except OSError:
            findings.append(f"unreadable, so unscanned: {rel}")
            continue
        n += 1
        for match in CANARY_RE.finditer(data):
            line = data.count(b"\n", 0, match.start()) + 1
            findings.append(f"canary in {rel}:{line} (token digest {_sha256(match.group())[:12]})")
        if lines:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
            findings.extend(match_text(text, str(rel), lines, shingles, k))
    if n == 0:
        raise GateError(f"{target} holds no file: an empty scan is not a pass")
    notes = [f"{n} file(s) searched for canaries by bytes (.git and node_modules skipped; archives are not unpacked)"]
    if lines:
        notes.append(f"{PRIVATE_DIR}/ is present: UTF-8 files were also compared by whole lines and runs of {k} words")
    else:
        notes.append(f"{PRIVATE_DIR}/ is absent or holds no distinctive line here: canaries only, no content comparison")
    return findings, notes


# --- self-test: the comparison is shown to fire before its silence is recorded ---------------------

_ST_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


def _st_git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env={**os.environ, **_ST_ENV})


def self_test(k: int = SHINGLE_WORDS) -> dict[str, bool]:
    """Plant a synthetic private sentence in a scratch repository four ways and require each
    detector to find its own; require silence on the same repository before the planting."""
    nonce = secrets.token_hex(4)
    sentence = f"Synthetic planted sentence {nonce}: the walrus files quarterly estimates beside a tin lighthouse every other Tuesday."
    half = len(sentence) // 2
    cut = sentence.rfind(" ", 0, half)
    reflowed = sentence[:cut].upper().replace(":", " --") + "\n> " + sentence[cut + 1 :].replace(".", "")
    out: dict[str, bool] = {}
    with tempfile.TemporaryDirectory(prefix="privacy-compare-selftest-") as tmp:
        root = Path(tmp) / "repo"
        (root / "docs" / "private").mkdir(parents=True)
        _st_git(root, "init", "-q", "-b", "main")
        (root / ".gitignore").write_text("docs/private/\n")
        (root / "README.md").write_text("A public sentence that has nothing to do with any private file at all.\n")
        (root / "docs" / "private" / "note.md").write_text(f"# note\n\n{sentence}\n")
        plant(root, per_file=True)
        _st_git(root, "add", "-A")
        _st_git(root, "commit", "-q", "-m", "init")
        gate, runs, _ = compare_worktree(root, k)
        past, _ = compare_history(root, k)
        canaries, _ = scan_canaries(root, history=True)
        out["control_clean"] = not (gate or runs or past or canaries)

        (root / "quoted.md").write_text(f"intro\n{sentence}\n")
        _st_git(root, "add", "-A")
        _st_git(root, "commit", "-q", "-m", "quote")
        out["line"] = any("quoted.md:2" in f for f in privacy_gate.check_content_leak(root))
        _st_git(root, "rm", "-q", "quoted.md")
        _st_git(root, "commit", "-q", "-m", "unquote")
        gate, runs, _ = compare_worktree(root, k)
        past, _ = compare_history(root, k)
        out["history"] = not gate and not runs and any("private line in blob" in f for f in past)

        (root / "reflowed.md").write_text(reflowed + "\n")
        _st_git(root, "add", "-A")
        _st_git(root, "commit", "-q", "-m", "reflow")
        gate, runs, _ = compare_worktree(root, k)
        out["reflow"] = not gate and any("reflowed.md:" in f for f in runs)

        note = (root / "docs" / "private" / "note.md").read_bytes()
        (root / "copied.bin").write_bytes(b"\x00\xff" + note)
        _st_git(root, "add", "-A")
        _st_git(root, "commit", "-q", "-m", "copy")
        canaries, _ = scan_canaries(root, history=False)
        out["canary"] = any("copied.bin" in f for f in canaries)
        printed = "\n".join([*gate, *runs, *past, *canaries])
        out["no_content_printed"] = nonce not in printed and "walrus" not in printed.lower()
    return out


# --- the receipt ---------------------------------------------------------------------------------


def _release_digest(root: Path, rel: str) -> str | None:
    base = root / rel
    if not base.is_dir():
        return None
    h = hashlib.sha256()
    for path in sorted(p for p in base.rglob("*") if p.is_file() and "node_modules" not in p.parts):
        h.update(str(path.relative_to(base)).encode() + b"\0" + _sha256(path.read_bytes()).encode() + b"\n")
    return h.hexdigest()


def _key(root: Path, *, create: bool) -> bytes | None:
    path = root / KEY_FILE
    if path.is_file():
        return bytes.fromhex(path.read_text().strip())
    if not create:
        return None
    key = secrets.token_bytes(32)
    path.write_text(key.hex() + "\n")
    path.chmod(0o600)
    return key


def _corpus_commitment(root: Path, key: bytes) -> str:
    """Keyed digest of the private lines the comparison used, the key file's own line excluded.
    Without the key it is indistinguishable from random; with it, the operator's machine can
    tell whether the private notes changed after a receipt was taken."""
    key_line = privacy_gate._normalise(key.hex())
    lines = sorted(d for line, d in ((n, _sha256(n.encode())) for n in privacy_gate._private_lines(root)) if line != key_line)
    return hmac.new(key, "\n".join(lines).encode(), hashlib.sha256).hexdigest()


def _canonical(receipt: dict[str, Any]) -> bytes:
    body = {**receipt, "commitments": {k: v for k, v in receipt["commitments"].items() if k != "receipt"}}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def render(receipt: dict[str, Any]) -> str:
    return json.dumps(receipt, indent=2, sort_keys=True) + "\n"


def attest(root: Path, *, k: int = SHINGLE_WORDS, now: dt.datetime | None = None) -> tuple[dict[str, Any] | None, list[str]]:
    """Run the comparison on the machine that holds docs/private/. Returns (receipt, findings);
    the receipt is None when anything was found or the run would be vacuous."""
    if not (root / PRIVATE_DIR).is_dir():
        raise GateError(f"{PRIVATE_DIR}/ is absent: there is nothing to compare and nothing to attest")
    if not privacy_gate._private_lines(root):
        raise GateError(f"{PRIVATE_DIR}/ holds no text line of {privacy_gate.MIN_LEAK_CHARS} characters or more: the comparison would be vacuous")
    if privacy_gate.is_shallow(root):
        raise GateError("shallow clone: history cannot be compared")
    if not SHINGLE_WORDS <= k <= SHINGLE_WORDS_MAX:
        raise GateError(f"word-run window must be between {SHINGLE_WORDS} and {SHINGLE_WORDS_MAX}")
    dirty = [line for line in _git(root, "status", "--porcelain", "--untracked-files=no").splitlines() if line[3:] != RECEIPT]
    if dirty:
        raise GateError(f"{len(dirty)} tracked file(s) differ from HEAD: a receipt names a commit, so compare a committed tree")

    tested = self_test(k)
    gate_findings, _ = privacy_gate.run(root, require_history=True)
    content = set(privacy_gate.check_content_leak(root))
    gate_other = [f for f in gate_findings if f not in content]
    line, runs, n_files = compare_worktree(root, k)
    past, n_blobs = compare_history(root, k)
    canaries, _ = scan_canaries(root, history=True)
    findings = [*gate_other, *line, *runs, *past, *canaries, *(f"self-test: detector `{name}` did not fire" for name, ok in tested.items() if not ok)]

    commit = _git(root, "rev-parse", "HEAD").strip()
    directory, every = canary_state(root)
    key = _key(root, create=True)
    assert key is not None
    receipt: dict[str, Any] = {
        "schema": SCHEMA,
        "taken_utc": (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": commit,
        "tree": _git(root, "rev-parse", "HEAD^{tree}").strip(),
        "tools": {path: _sha256(_blob_at(root, commit, path) or b"") for path in TOOLS},
        "parameters": {"min_leak_chars": privacy_gate.MIN_LEAK_CHARS, "shingle_words": k},
        "release_trees": {rel: _release_digest(root, rel) for rel in privacy_gate.RELEASE_DIRS},
        "private": {"present": True, "distinctive_lines": True, "canary_directory": directory, "canary_every_text_file": every},
        "compared": {
            "public_files": n_files,
            "history_blobs": n_blobs,
            "history_all_refs": True,
            "commit_blobs": _commit_blob_count(root, commit),
        },
        "findings": {
            "gate": len(gate_other), "line": len(line), "word_run": len(runs),
            "history": len(past), "canary": len(canaries),
        },
        "self_test": tested,
        "commitments": {"private_corpus": _corpus_commitment(root, key)},
    }
    receipt["commitments"]["receipt"] = hmac.new(key, _canonical(receipt), hashlib.sha256).hexdigest()
    return (None if findings else receipt), findings


_SELF_TEST_KEYS = ("canary", "control_clean", "history", "line", "no_content_printed", "reflow")
_FINDING_KEYS = ("canary", "gate", "history", "line", "word_run")


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise ReceiptError(message)


def _is_int(value: object) -> bool:
    return type(value) is int and value >= 0


def validate_schema(receipt: object) -> dict[str, Any]:
    """Closed schema: every key is named here and every value is a boolean, a non-negative
    integer, a hex digest or a UTC second. A receipt cannot carry a sentence."""
    _require(isinstance(receipt, dict), "receipt is not an object")
    assert isinstance(receipt, dict)
    expected = {"schema", "taken_utc", "commit", "tree", "tools", "parameters", "release_trees", "private", "compared", "findings", "self_test", "commitments"}
    _require(set(receipt) == expected, f"receipt keys differ from the schema: {sorted(set(receipt) ^ expected)}")
    _require(receipt["schema"] == SCHEMA, "unknown schema")
    _require(isinstance(receipt["taken_utc"], str) and _UTC.fullmatch(receipt["taken_utc"]) is not None, "taken_utc is not a UTC second")
    for name in ("commit", "tree"):
        _require(isinstance(receipt[name], str) and _HEX40.fullmatch(receipt[name]) is not None, f"{name} is not a 40-hex id")

    def block(name: str, keys: Iterable[str], ok: Any, what: str) -> dict[str, Any]:
        value = receipt[name]
        _require(isinstance(value, dict) and set(value) == set(keys), f"`{name}` keys differ from the schema")
        _require(all(ok(v) for v in value.values()), f"`{name}` holds a value that is not {what}")
        return dict(value)

    def hex64(v: object) -> bool:
        return isinstance(v, str) and _HEX64.fullmatch(v) is not None

    block("tools", TOOLS, hex64, "a SHA-256")
    block("parameters", ("min_leak_chars", "shingle_words"), _is_int, "a non-negative integer")
    block("release_trees", privacy_gate.RELEASE_DIRS, lambda v: v is None or hex64(v), "null or a SHA-256")
    block("private", ("present", "distinctive_lines", "canary_directory", "canary_every_text_file"), lambda v: isinstance(v, bool), "a boolean")
    compared = block("compared", ("public_files", "history_blobs", "history_all_refs", "commit_blobs"), lambda v: isinstance(v, bool) or _is_int(v), "a count or a boolean")
    _require(compared["history_all_refs"] is True and all(_is_int(compared[c]) for c in ("public_files", "history_blobs", "commit_blobs")), "`compared` is mistyped")
    block("findings", _FINDING_KEYS, _is_int, "a non-negative integer")
    block("self_test", _SELF_TEST_KEYS, lambda v: isinstance(v, bool), "a boolean")
    block("commitments", ("private_corpus", "receipt"), hex64, "a keyed SHA-256")
    return dict(receipt)


def verify(root: Path, receipt: dict[str, Any]) -> list[str]:
    """Hold a schema-valid receipt to this clone. Raises ReceiptError; returns notes."""
    notes = []
    commit = receipt["commit"]
    _require(not privacy_gate.is_shallow(root), "shallow clone: the receipt's commit cannot be placed in history")
    _require(_git_ok(root, "cat-file", "-e", f"{commit}^{{commit}}"), "the receipt names a commit this clone does not hold")
    _require(_git_ok(root, "merge-base", "--is-ancestor", commit, "HEAD"), "the receipt's commit is not an ancestor of HEAD")
    _require(_git(root, "rev-parse", f"{commit}^{{tree}}").strip() == receipt["tree"], "the receipt's tree is not its commit's tree")
    for path in TOOLS:
        blob = _blob_at(root, commit, path)
        _require(blob is not None and _sha256(blob) == receipt["tools"][path], f"{path} at the receipt's commit is not the file the receipt hashed")
    params = receipt["parameters"]
    _require(params["min_leak_chars"] == privacy_gate.MIN_LEAK_CHARS, "the receipt's line threshold is not the gate's")
    _require(SHINGLE_WORDS <= params["shingle_words"] <= SHINGLE_WORDS_MAX, "the receipt's word-run window is outside the allowed range")
    _require(receipt["private"]["present"] and receipt["private"]["distinctive_lines"], "the receipt records a vacuous comparison")
    nonzero = sorted(name for name, n in receipt["findings"].items() if n)
    _require(not nonzero, f"the receipt records findings: {', '.join(nonzero)}")
    silent = sorted(name for name, ok in receipt["self_test"].items() if not ok)
    _require(not silent, f"the receipt records a detector that did not fire: {', '.join(silent)}")
    _require(receipt["compared"]["commit_blobs"] == _commit_blob_count(root, commit), "the receipt's count of blobs reachable from its commit is not this clone's")
    _require(receipt["compared"]["history_blobs"] >= receipt["compared"]["commit_blobs"], "the receipt compared fewer blobs than its own commit reaches")
    if not receipt["private"]["canary_directory"]:
        notes.append("the operator's docs/private/ carried no directory canary when the receipt was taken")
    if not receipt["private"]["canary_every_text_file"]:
        notes.append("not every .md/.txt under the operator's docs/private/ carried a canary when the receipt was taken")

    key = _key(root, create=False) if (root / PRIVATE_DIR).is_dir() else None
    if key is None:
        notes.append("no operator key here: the receipt's keyed commitment was not verified (it can be only on the machine that wrote it)")
    else:
        mac = hmac.new(key, _canonical(receipt), hashlib.sha256).hexdigest()
        _require(hmac.compare_digest(mac, receipt["commitments"]["receipt"]), "the keyed commitment does not verify under this machine's key: this machine did not write this receipt")
        notes.append("keyed commitment verified under this machine's key")
    return notes


def uncompared(root: Path, receipt: dict[str, Any]) -> list[str]:
    """What the receipt does not cover on this clone: public paths changed since its commit,
    release trees that differ from the ones it hashed, private notes that changed since."""
    out = [
        f"changed since the receipt: {path}"
        for path in _git(root, "diff", "--name-only", "-z", receipt["commit"], "--").split("\0")
        if path and path != RECEIPT
    ]
    for rel in privacy_gate.RELEASE_DIRS:
        here = _release_digest(root, rel)
        if here is not None and here != receipt["release_trees"][rel]:
            was = "absent" if receipt["release_trees"][rel] is None else "different"
            out.append(f"release tree {rel}/ was {was} when the receipt was taken")
    key = _key(root, create=False) if (root / PRIVATE_DIR).is_dir() else None
    if key is not None and _corpus_commitment(root, key) != receipt["commitments"]["private_corpus"]:
        out.append(f"{PRIVATE_DIR}/ changed since the receipt (keyed commitment differs)")
    return out


def check(root: Path, *, history: bool, require_current: bool) -> tuple[str, list[str], list[str]]:
    """(status, findings, notes). Status is UNATTESTED, STALE or CURRENT; any finding fails."""
    if privacy_gate._git(root, "rev-parse", "--is-inside-work-tree", check=False).stdout.strip() != "true":
        raise GateError(f"{root} is not a git work tree")
    notes: list[str] = []
    do_history = history and not privacy_gate.is_shallow(root)
    if history and not do_history:
        notes.append("shallow clone: history was not searched for canaries")
    findings, n_blobs = scan_canaries(root, history=do_history)
    notes.append(f"canary scan: tracked files and release trees{f', {n_blobs} reachable blobs' if do_history else ''}")
    path = root / RECEIPT
    status = "UNATTESTED"
    if not path.is_file():
        notes.append(f"{RECEIPT} is absent: no operator-local comparison is recorded for any commit of this history")
    else:
        try:
            receipt = validate_schema(json.loads(path.read_text(encoding="utf-8")))
            _require(path.read_text(encoding="utf-8") == render(receipt), "the receipt is not in the form `attest` writes")
            notes.extend(verify(root, receipt))
            gaps = uncompared(root, receipt)
            status = "STALE" if gaps else "CURRENT"
            notes.append(f"receipt taken {receipt['taken_utc']} for commit {receipt['commit'][:12]}")
            notes.extend(gaps[:20])
            if len(gaps) > 20:
                notes.append(f"... and {len(gaps) - 20} more uncompared path(s)")
        except (ReceiptError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            findings.append(f"invalid receipt: {exc}")
            status = "INVALID"
    if require_current and status != "CURRENT" and status != "INVALID":
        findings.append(f"--require-current: the comparison is {status} for this tree")
    return status, findings, notes


# --- cli -----------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0911, PLR0912
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    p_plant = sub.add_parser("plant", help="operator: write canaries under docs/private/")
    p_plant.add_argument("--per-file", action="store_true", help="also append one to every .md/.txt that lacks one")
    p_attest = sub.add_parser("attest", help="operator: compare and, if nothing is found, write the receipt")
    p_attest.add_argument("--shingle-words", type=int, default=SHINGLE_WORDS)
    p_check = sub.add_parser("check", help="any clone: canary scan, and the receipt held to this history")
    p_check.add_argument("--require-current", action="store_true", help="fail unless a receipt covers exactly this tree")
    p_check.add_argument("--no-history", action="store_true", help="do not search reachable blobs for canaries")
    p_tree = sub.add_parser("scan-tree", help="any machine: search a directory that is not a checkout (a download of what was published) for canaries; with docs/private/ present, compare its text too")
    p_tree.add_argument("target", type=Path)
    sub.add_parser("self-test", help="any clone: show each detector firing on a planted synthetic leak")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.command == "plant":
            for line in plant(root, per_file=args.per_file):
                print(f"privacy-compare: {line}")
            return 0
        if args.command == "self-test":
            tested = self_test()
            for name, ok in sorted(tested.items()):
                print(f"privacy-compare: self-test {name}: {'held' if ok else 'FAILED'}")
            return 0 if all(tested.values()) else 1
        if args.command == "scan-tree":
            findings, notes = scan_tree(root, args.target)
            for note in notes:
                print(f"privacy-compare: note: {note}")
            for finding in findings:
                print(f"privacy-compare: {finding}", file=sys.stderr)
            if findings:
                print(f"privacy-compare: REFUSING, {len(findings)} finding(s) in {args.target}.", file=sys.stderr)
                return 1
            print(f"privacy-compare: nothing found in {args.target}.")
            return 0
        if args.command == "attest":
            receipt, findings = attest(root, k=args.shingle_words)
            if receipt is None:
                for finding in findings:
                    print(f"privacy-compare: {finding}", file=sys.stderr)
                print(f"privacy-compare: REFUSING, {len(findings)} finding(s); no receipt written.", file=sys.stderr)
                return 1
            (root / RECEIPT).write_text(render(receipt), encoding="utf-8")
            print(f"privacy-compare: nothing found over {receipt['compared']['public_files']} public files and {receipt['compared']['history_blobs']} reachable blobs.")
            print(f"privacy-compare: wrote {RECEIPT} for commit {receipt['commit'][:12]}; commit it alone, on top of that commit.")
            return 0
        status, findings, notes = check(root, history=not args.no_history, require_current=args.require_current)
    except GateError as exc:
        print(f"privacy-compare: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    for note in notes:
        print(f"privacy-compare: note: {note}")
    for finding in findings:
        print(f"privacy-compare: {finding}", file=sys.stderr)
    if findings:
        print(f"privacy-compare: REFUSING, {len(findings)} finding(s). Operator-local comparison: {status}.", file=sys.stderr)
        return 1
    print(f"privacy-compare: no canary found. Operator-local comparison: {status}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
