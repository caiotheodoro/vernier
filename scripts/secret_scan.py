"""Secret scan over every tracked file and, with `--history`, every blob any ref can reach.

`.gitignore` keeps `.env` out; nothing checked that a credential was not pasted into a tracked
script, a cloud launcher, a notebook cell or a doc. This does, with no dependency beyond git.
A one-member hosted validation-log zip is binary outside but text evidence inside, so its
`validate.log` member is scanned in memory rather than skipped with other binary blobs (D252).

A finding prints the rule, the location and a 12-hex digest of the match -- never the match.
The rules are provider token shapes plus one assignment rule for the variables
`.env.example` names; a rule that needs a waiver gets one in `ALLOWLIST` with its reason.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import validation_log_zip as vzip

_REPO_ROOT = Path(__file__).resolve().parent.parent

RULES: dict[str, re.Pattern[str]] = {
    "private-key-block": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    "aws-access-key-id": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "github-token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    "huggingface-token": re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    "openai-or-anthropic-key": re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{24,}\b"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "slack-token": re.compile(r"\bxox[abeprs]-[A-Za-z0-9-]{10,}\b"),
    "modal-token": re.compile(r"\ba[ks]-[A-Za-z0-9]{20,}\b"),
    "vercel-token": re.compile(r"\bvc[a-z]_[A-Za-z0-9]{24,}\b"),
    "url-with-credentials": re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@'\"]+:[^\s/:@'\"$<{]{6,}@"),
    # KEY=value with a literal value: a shell/env/YAML line, or a quoted literal in code. A
    # value that is a lookup (`$VAR`, `${{ secrets.X }}`, `os.environ[...]`) is not a literal.
    "credential-assignment": re.compile(
        r"""(?ix)
        \b[A-Z0-9_]*(?:TOKEN|SECRET|API_KEY|APIKEY|PASSWORD|PASSWD)[A-Z0-9_]*
        \s*[:=]\s*
        (?: (["'])(?P<quoted>[A-Za-z0-9_\-+/=.]{12,})\1
          | (?P<bare>[A-Za-z0-9_\-+/=]{16,})(?=\s*(?:\#.*)?$) )
        """
    ),
}

# The assignment rule's bare form only makes sense where `KEY=value` is the file's syntax.
_BARE_ASSIGNMENT_SUFFIXES = (".env", ".sh", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".example")

# (rule, path, 12-hex digest of the match) -> reason. An entry is a published statement that
# a secret-shaped string is not one, narrowed to one path and one digest.
ALLOWLIST: dict[tuple[str, str, str], str] = {
    (
        "credential-assignment",
        "docs/archive/objects/83ba87b974a9468f4a4a6ed62c87c8bbeb74134239b8dc2e1a8ac99c62a10825.log",
        "ac1ae4862946",
    ): (
        "archived postdelete validation evidence: the value is a random synthetic positive-control "
        "token generated inside the test, not a credential; the archive object path is content-addressed, "
        "so this waiver covers those bytes only"
    ),
    (
        "credential-assignment",
        "docs/archive/objects/2db1be1e8116149afab182f95854b2f27f13776ea4434adc05455d9bce639953.zip!validate.log",
        "9e8a87bb9b62",
    ): (
        "archived hosted validation log of run 47625766055 (one-member validate.log zip): the value is the "
        "random token scripts/privacy_comparison_path.py builds as 'synthetic' + secrets.token_hex(8) inside "
        "its rehearsal, printed six times by pytest as a local of a failing test, not a credential; the archive "
        "object path is content-addressed, so this waiver covers those bytes only (D347)"
    ),
}


@dataclass(frozen=True)
class HistoryWaiver:
    """One finding in one exact blob that is published as not being a credential.

    Narrower than `ALLOWLIST` on purpose: the key is the full blob id and the entry also pins
    the blob's SHA-256, so it covers that byte sequence and nothing else. The same string at
    the same path in any other blob, a second finding in the waived blob, or the waived blob
    in the work tree is still refused. `--no-waivers` ignores the table.
    """

    rule: str
    line: int
    digest: str
    blob_sha256: str
    reason: str


# Full blob id -> waiver. Applied by `--history` only; every use is printed.
HISTORY_WAIVERS: dict[str, HistoryWaiver] = {
    "6369911b794d47a14b1fc47b3594b9a0767d5f87": HistoryWaiver(
        rule="private-key-block",
        line=219,
        digest="03d104c669e3",
        blob_sha256="9377338bfcb54af7ef010d0b4b0d5f49fab0beae1658e0eafef08109efd7c933",
        reason=(
            "tests/test_build_release.py at 3b50d50 on hillclimb/w1/vernier-artifact-release: a "
            "key header with no key under it, a negative fixture for the release gate. Split "
            "in 6fc2a3a; never in this branch's history (D107, D109)."
        ),
    ),
}

_BINARY_SNIFF = 8192


@dataclass(frozen=True)
class Finding:
    rule: str
    where: str  # "path:line" for the work tree, "blob <sha> (path):line" for history
    path: str
    digest: str
    line: int = 0

    def render(self) -> str:
        return f"{self.rule}: {self.where} (match digest {self.digest})"


def _digest(match: str) -> str:
    return hashlib.sha256(match.encode()).hexdigest()[:12]


def scan_text(text: str, path: str, where: str | None = None) -> Iterator[Finding]:
    bare_ok = path.endswith(_BARE_ASSIGNMENT_SUFFIXES) or Path(path).name.startswith(".env")
    for number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in RULES.items():
            for match in pattern.finditer(line):
                secret = match.group(0)
                if rule == "credential-assignment":
                    quoted, bare = match.group("quoted"), match.group("bare")
                    if bare is not None and not bare_ok:
                        continue
                    secret = quoted or bare
                    if _is_placeholder(secret):
                        continue
                digest = _digest(secret)
                if (rule, path, digest) in ALLOWLIST:
                    continue
                yield Finding(rule, f"{where or path}:{number}", path, digest, number)


def _is_placeholder(value: str) -> bool:
    """A value with no digit-and-letter mix, or an obvious stand-in, is not a credential."""
    lowered = value.lower()
    if any(word in lowered for word in ("example", "placeholder", "changeme", "your", "xxxx", "dummy", "redacted")):
        return True
    if len(set(value)) < 6:
        return True
    has_digit = any(c.isdigit() for c in value)
    has_alpha = any(c.isalpha() for c in value)
    # An identifier (`MODAL_TOKEN_SECRET`, `hand_count`) or a dotted name is a reference.
    return not (has_digit and has_alpha)


def _is_binary(data: bytes) -> bool:
    return b"\0" in data[:_BINARY_SNIFF]


def _git(root: Path, *args: str) -> bytes:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.decode().strip()}")
    return proc.stdout


def _validation_log_zip_text(data: bytes) -> str | None:
    """The text of a one-member `validate.log` zip, if these bytes are that container.

    Rule-15 validation-log artifacts are binary zip blobs whose evidence content is one text
    log. Scanning only the outer bytes would silently skip that text. This helper does not
    admit the file anywhere; release hygiene and the evidence archive decide that separately.
    """
    payload, error = vzip.single_member_payload(data)
    if error is not None or payload is None:
        return None
    return payload.decode("utf-8", errors="replace")


def scan_worktree(root: Path) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    scanned = 0
    for rel in sorted(p for p in _git(root, "ls-files", "-z").decode().split("\0") if p):
        path = root / rel
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        scan_path = rel
        if _is_binary(data):
            nested = _validation_log_zip_text(data)
            if nested is None:
                continue
            text = nested
            scan_path = f"{rel}!{vzip.VALIDATION_LOG_MEMBER}"
        else:
            scanned += 1
            text = data.decode("utf-8", errors="replace")
        findings.extend(scan_text(text, scan_path))
    return findings, scanned


def _history_blobs(root: Path) -> dict[str, str]:
    """Blob sha -> one path it was committed under, for every object any ref reaches."""
    blobs: dict[str, str] = {}
    for line in _git(root, "rev-list", "--objects", "--all").decode().splitlines():
        sha, _, path = line.partition(" ")
        if path:
            blobs.setdefault(sha, path)
    return blobs


def _cat_blobs(root: Path, shas: Iterable[str]) -> Iterator[tuple[str, bytes]]:
    proc = subprocess.Popen(
        ["git", "-C", str(root), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    assert proc.stdin is not None and proc.stdout is not None
    try:
        for sha in shas:
            proc.stdin.write(sha.encode() + b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header) != 3:
                continue
            size = int(header[2])
            data = proc.stdout.read(size)
            proc.stdout.read(1)
            if header[1] == b"blob":
                yield sha, data
    finally:
        proc.stdin.close()
        proc.wait()


def _waived(sha: str, data: bytes, finding: Finding, waivers: dict[str, HistoryWaiver]) -> bool:
    waiver = waivers.get(sha)
    return (
        waiver is not None
        and (finding.rule, finding.line, finding.digest) == (waiver.rule, waiver.line, waiver.digest)
        and hashlib.sha256(data).hexdigest() == waiver.blob_sha256
    )


def scan_history(
    root: Path, waivers: dict[str, HistoryWaiver] | None = None
) -> tuple[list[Finding], int, list[Finding]]:
    """Findings, text blobs scanned, and the findings a waiver in `waivers` covered."""
    waivers = waivers or {}
    blobs = _history_blobs(root)
    findings: list[Finding] = []
    waived: list[Finding] = []
    scanned = 0
    for sha, data in _cat_blobs(root, blobs):
        path = blobs[sha]
        scan_path = path
        if _is_binary(data):
            nested = _validation_log_zip_text(data)
            if nested is None:
                continue
            text = nested
            scan_path = f"{path}!{vzip.VALIDATION_LOG_MEMBER}"
        else:
            scanned += 1
            text = data.decode("utf-8", errors="replace")
        for finding in scan_text(text, scan_path, where=f"blob {sha[:12]} ({scan_path})"):
            (waived if _waived(sha, data, finding, waivers) else findings).append(finding)
    return findings, scanned, waived


def _full_sha(finding: Finding) -> str:
    prefix = finding.where.split()[1]
    return next(sha for sha in HISTORY_WAIVERS if sha.startswith(prefix))


def refs_reaching(root: Path, blob_prefixes: set[str]) -> dict[str, list[str]]:
    """Which refs (and HEAD) reach each blob. Run only for blobs with a finding: it changes no
    verdict, it says where the blob lives, so a refusal caused by another branch is not mistaken
    for one caused by the commit under test (docs/DECISIONS.md D110)."""
    reached: dict[str, list[str]] = {prefix: [] for prefix in sorted(blob_prefixes)}
    refs = ["HEAD", *_git(root, "for-each-ref", "--format=%(refname)").decode().split()]
    for ref in refs:
        objects = {line.split(" ", 1)[0] for line in _git(root, "rev-list", "--objects", ref).decode().splitlines()}
        for prefix in reached:
            if any(sha.startswith(prefix) for sha in objects):
                reached[prefix].append(ref)
    return reached


def is_shallow(root: Path) -> bool:
    return _git(root, "rev-parse", "--is-shallow-repository").decode().strip() == "true"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    parser.add_argument("--history", action="store_true", help="also scan every blob any ref reaches")
    parser.add_argument("--no-waivers", action="store_true", help="ignore HISTORY_WAIVERS: report every finding")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        findings, scanned = scan_worktree(root)
        print(f"secret-scan: {scanned} tracked text files scanned against {len(RULES)} rules.")
        if args.history:
            if is_shallow(root):
                print("secret-scan: REFUSING, --history in a shallow clone scans nothing it claims to.", file=sys.stderr)
                return 2
            past, n_blobs, waived = scan_history(root, {} if args.no_waivers else HISTORY_WAIVERS)
            print(f"secret-scan: {n_blobs} text blobs in history scanned.")
            for finding in waived:
                print(f"secret-scan: WAIVED {finding.render()}: {HISTORY_WAIVERS[_full_sha(finding)].reason}")
            seen = {(f.rule, f.digest) for f in findings}
            new = [f for f in past if (f.rule, f.digest) not in seen]
            findings.extend(new)
            blobs = {m.group(1) for f in new if (m := re.match(r"blob ([0-9a-f]+) ", f.where))}
            for blob, refs in refs_reaching(root, blobs).items():
                head = "HEAD reaches it" if "HEAD" in refs else "HEAD does not reach it"
                others = [r for r in refs if r != "HEAD"]
                print(f"secret-scan: blob {blob}: {head}; reached by {', '.join(others) or 'no ref'}", file=sys.stderr)
    except RuntimeError as exc:
        print(f"secret-scan: REFUSING, could not run: {exc}", file=sys.stderr)
        return 2
    if findings:
        for finding in findings:
            print(f"secret-scan: {finding.render()}", file=sys.stderr)
        print(f"secret-scan: REFUSING, {len(findings)} finding(s). Rotate the credential first; removing the line does not unpublish it.", file=sys.stderr)
        return 1
    print("secret-scan: no credential-shaped string found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
