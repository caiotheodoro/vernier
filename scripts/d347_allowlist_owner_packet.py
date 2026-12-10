"""The owner packet for D347's one secret-scan allowlist entry: evidence, scope, options. Decides nothing.

Wave-28 integration added one `ALLOWLIST` entry to `scripts/secret_scan.py` (D347) and said the
owner may reverse it. This writes what that ruling can be read from, computed from the committed
bytes: what the entry is keyed to, what it lets through and what it still refuses, what the
value's shape is, where else the value occurs, and what each ruling on record would require next.

The secret-shaped string is never written: the packet carries its 12-hex digest, its shape and
its count. Nothing here edits the scan, the allowlist, the archive or any pin. No option is
recommended.

    python3 scripts/d347_allowlist_owner_packet.py --write
    python3 scripts/d347_allowlist_owner_packet.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import secret_scan  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent
PACKET_JSON = "docs/observations/d347-secret-allowlist-owner-packet/packet.json"
PACKET_MD = "docs/observations/d347-secret-allowlist-owner-packet/packet.md"
SCHEMA = "d347-secret-allowlist-owner-packet-v1"
STATE = "NOT DECIDED"

RULE = "credential-assignment"
OBJECT = "docs/archive/objects/2db1be1e8116149afab182f95854b2f27f13776ea4434adc05455d9bce639953.zip"
DIGEST = "9e8a87bb9b62"
KEY = (RULE, f"{OBJECT}!validate.log", DIGEST)
GENERATOR_FILE = "scripts/privacy_comparison_path.py"
GENERATOR_EXPRESSION = '"synthetic" + secrets.token_hex(8)'
_OWN_FILES = ("scripts/d347_allowlist_owner_packet.py", "tests/test_d347_allowlist_owner_packet.py")
_VALUE_SHAPE = re.compile(r"synthetic[0-9a-f]{16}")
_W20_PIN = re.compile(r'waiver\["worktree_waiver_count"\] == (\d+)')
_PYTEST_SECTION = re.compile(r"^_{3,} (.+?) _{3,}$")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 - git's object id


def _tracked(root: Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True).stdout
    return sorted(p for p in out.decode().split("\0") if p)


def _findings(text: str, path: str, allowlist: dict[tuple[str, str, str], str]) -> list[secret_scan.Finding]:
    """`scan_text` under a given allowlist, with the module's own table restored afterwards."""
    saved = dict(secret_scan.ALLOWLIST)
    try:
        secret_scan.ALLOWLIST.clear()
        secret_scan.ALLOWLIST.update(allowlist)
        return list(secret_scan.scan_text(text, path))
    finally:
        secret_scan.ALLOWLIST.clear()
        secret_scan.ALLOWLIST.update(saved)


def _values(text: str, findings: list[secret_scan.Finding]) -> tuple[set[str], set[str]]:
    """The matched values (kept in memory only) and the variable names they are assigned to."""
    lines = text.splitlines()
    values: set[str] = set()
    names: set[str] = set()
    for finding in findings:
        for match in secret_scan.RULES[finding.rule].finditer(lines[finding.line - 1]):
            value = match.group("quoted") or match.group("bare")
            if value and hashlib.sha256(value.encode()).hexdigest()[:12] == finding.digest:
                values.add(value)
                names.add(re.split(r"\s*[:=]", match.group(0), maxsplit=1)[0])
    return values, names


def _sections(text: str, line_numbers: list[int]) -> list[str]:
    lines = text.splitlines()
    found: list[str] = []
    for number in line_numbers:
        title = next((m.group(1) for line in reversed(lines[:number]) if (m := _PYTEST_SECTION.match(line))), "none")
        if title not in found:
            found.append(title)
    return found


def _occurrences_elsewhere(root: Path, value: str) -> list[str]:
    needle = value.encode()
    hits: list[str] = []
    for rel in _tracked(root):
        path = root / rel
        if rel == OBJECT or not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        nested = secret_scan._validation_log_zip_text(data) if secret_scan._is_binary(data) else None
        if needle in data or (nested is not None and value in nested):
            hits.append(rel)
    return hits


def _options() -> list[dict[str, Any]]:
    return [
        {
            "id": "approve-as-written",
            "what": "The owner ratifies the D347 entry unchanged, in a dated entry of the owner's in docs/DECISIONS.md.",
            "requires_next": [
                "The wave-20 control tests/test_w20_integration_audit.py pins one work-tree waiver and scripts/w20_integration_audit.py calls the surface narrow only for exactly one entry; with two entries both stay red until they are reset in the open with their own decision entry. That reset is a methodology record, separate from this ruling.",
                "Nothing else in the scan changes: rules, patterns, HISTORY_WAIVERS and the first entry are as committed.",
            ],
            "leaves_open": "The entry trusts the path to mean those bytes; scripts/secret_scan.py does not hash the object itself (see `integrity`). A later archived red log that prints the same kind of token needs its own entry.",
        },
        {
            "id": "approve-with-tightening",
            "what": "The owner ratifies the reading that the value is not a credential, and asks for the entry to be narrowed further before it stands: the scan itself refuses the waiver unless the object's bytes hash to its file name, and/or the key carries the full 64-hex digest instead of 12.",
            "requires_next": [
                "A change to scripts/secret_scan.py that only adds refusals, with tests and a decision entry; it would apply to the wave-20 entry too.",
                "The same wave-20 control reset as approve-as-written.",
            ],
            "leaves_open": "More machinery in a gate that is otherwise dependency-free; the archived bytes still contain the string.",
        },
        {
            "id": "reject-revert-entry-only",
            "what": "The owner rejects the entry and it is reverted; the archived object stays.",
            "requires_next": [
                "scripts/secret_scan.py refuses the findings counted under `without_entry` in the work tree and in history. `make validate` and the pre-commit hook (scripts/pre-commit runs secret-scan) refuse while the object is tracked.",
                "The wave-20 control returns to one entry and passes on that count.",
            ],
            "leaves_open": "No machine path to a green exact-head validation while the object is tracked; this is the state D347 found at 2139a3147b24.",
        },
        {
            "id": "reject-remove-object",
            "what": "The owner rejects the entry and the archived object leaves the work tree (dropped, or replaced by an edited copy under a new digest).",
            "requires_next": [
                "docs/archive/MANIFEST.json, docs/archive/README.md and every file under `object_cited_by` are retaken by their generators; the archive no longer holds the byte-for-byte artifact GitHub served for that run, and the artifact's own digest (in the manifest row) would not match an edited copy.",
                "The blob stays reachable from history, so `python3 scripts/secret_scan.py --history` (the CI `history` job) still refuses it unless a HISTORY_WAIVERS entry is added for the blob id under `object.git_blob_id` (another waiver, with the same question attached) or the branch history is rewritten.",
                "D347 states the archived bytes are not edited or dropped; this option reverses that sentence in the open.",
            ],
            "leaves_open": "Removing a tracked file does not unpublish bytes already pushed to the integration branch.",
        },
    ]


def build(root: Path = _REPO_ROOT) -> dict[str, Any]:
    reason = secret_scan.ALLOWLIST.get(KEY)
    data = (root / OBJECT).read_bytes()
    text = secret_scan._validation_log_zip_text(data)
    assert text is not None, f"{OBJECT} is not a one-member validate.log zip"
    scan_path = KEY[1]

    with_entry = _findings(text, scan_path, dict(secret_scan.ALLOWLIST))
    without = _findings(text, scan_path, {k: v for k, v in secret_scan.ALLOWLIST.items() if k != KEY})
    values, names = _values(text, without)
    line_numbers = [f.line for f in without]

    other_path = _findings(text, scan_path + ".elsewhere", dict(secret_scan.ALLOWLIST))
    mutated = text
    for value in values:
        mutated = mutated.replace(value, value[:-1] + ("0" if value[-1] != "0" else "1"))
    other_value = _findings(mutated, scan_path, dict(secret_scan.ALLOWLIST))

    manifest = json.loads((root / "docs/archive/MANIFEST.json").read_text())
    row = next((e for e in manifest["objects"] if e.get("object") == OBJECT), None)
    generator_text = (root / GENERATOR_FILE).read_text()
    w20_test = (root / "tests/test_w20_integration_audit.py").read_text()
    w20_pin = _W20_PIN.search(w20_test)
    w20_audit = json.loads((root / "docs/observations/w20-integration-audit/audit.json").read_text())["secret_waiver"]
    decisions = (root / "docs/DECISIONS.md").read_text()
    heading = next((line for line in decisions.splitlines() if line.startswith("## D347 ")), None)
    hook = (root / "scripts/pre-commit").read_text()
    sha_prefix = Path(OBJECT).stem

    return {
        "schema": SCHEMA,
        "state": STATE,
        "question": "Does the one work-tree secret-scan allowlist entry D347 added stand, stand narrowed further, or leave?",
        "recommendation": None,
        "decision_entry": {"id": "D347", "heading": heading, "says_owner_may_reverse": "the owner may reverse it" in decisions},
        "entry": {
            "present": reason is not None,
            "rule": RULE,
            "path": scan_path,
            "match_digest": DIGEST,
            "match_digest_hex_chars": len(DIGEST),
            "reason": reason,
            "worktree_allowlist_entries": len(secret_scan.ALLOWLIST),
            "history_waiver_entries": len(secret_scan.HISTORY_WAIVERS),
            "rules": len(secret_scan.RULES),
        },
        "object": {
            "path": OBJECT,
            "bytes": len(data),
            "sha256": _sha256(data),
            "file_name_is_sha256_of_bytes": Path(OBJECT).stem == _sha256(data),
            "git_blob_id": _git_blob_id(data),
            "member": "validate.log",
            "member_bytes": len(text.encode()),
            "member_sha256": _sha256(text.encode()),
            "manifest_row": None
            if row is None
            else {
                "kind": row["kind"],
                "run_id": row["run"]["id"],
                "run_conclusion": row["run"]["conclusion"],
                "run_head_branch": row["run"]["head_branch"],
                "run_head_sha": row["run"]["head_sha"],
                "artifact_id": row["artifact"]["id"],
                "artifact_digest": row["artifact"]["digest"],
                "artifact_digest_is_object_sha256": row["artifact"]["digest"] == "sha256:" + _sha256(data),
                "member_sha256_agrees": row["validation_log"]["sha256"] == _sha256(text.encode()),
                "retrieved_utc": row["source"]["retrieved_utc"],
            },
        },
        "object_cited_by": [
            rel
            for rel in _tracked(root)
            if rel not in (OBJECT, PACKET_JSON, PACKET_MD, *_OWN_FILES)
            and (root / rel).is_file()
            and sha_prefix.encode() in (root / rel).read_bytes()
        ],
        "without_entry": {
            "findings": len(without),
            "rules": sorted({f.rule for f in without}),
            "digests": sorted({f.digest for f in without}),
            "lines_in_member": line_numbers,
            "assigned_to_names": sorted(names),
            "pytest_sections": _sections(text, line_numbers),
        },
        "with_entry": {"findings": len(with_entry)},
        "value": {
            "printed_here": False,
            "distinct_values": len(values),
            "shape": "synthetic + 16 lowercase hex characters",
            "every_value_has_that_shape": bool(values) and all(_VALUE_SHAPE.fullmatch(v) for v in values),
            "generator_file": GENERATOR_FILE,
            "generator_expression": GENERATOR_EXPRESSION,
            "generator_expression_occurrences": generator_text.count(GENERATOR_EXPRESSION),
            "tracked_files_holding_it_elsewhere": sorted({hit for v in values for hit in _occurrences_elsewhere(root, v)}),
            "limit": "Shape, length and generator agree with a per-run random test token. That is an inference: no check can prove a random string was never used as a credential anywhere.",
        },
        "width": {
            "same_bytes_at_another_path_findings": len(other_path),
            "another_value_at_this_path_findings": len(other_value),
            "another_value_digests_differ_from_entry": all(f.digest != DIGEST for f in other_value),
            "what": "Computed in memory with scripts/secret_scan.py's own scan_text and the committed allowlist: the same log under a different path, and the same log at this path with the value's last character changed, are both refused.",
        },
        "integrity": {
            "secret_scan_hashes_the_object": False,
            "what": "The entry is keyed to the path string and the 12-hex match digest. scripts/secret_scan.py does not itself check that the file at that path still hashes to its name; `make release-hygiene` (D252) and `make check-evidence-archive` (D151) do, and both are in `make validate`.",
            "pre_commit_runs_secret_scan": "secret-scan" in hook,
            "pre_commit_runs_release_hygiene": "release-hygiene" in hook,
            "pre_commit_runs_check_evidence_archive": "check-evidence-archive" in hook,
        },
        "wave20_control": {
            "test_pins_worktree_waiver_count": int(w20_pin.group(1)) if w20_pin else None,
            "committed_audit_worktree_waiver_count": w20_audit["worktree_waiver_count"],
            "committed_audit_narrow": w20_audit["narrow"],
            "agrees": w20_pin is not None and int(w20_pin.group(1)) == w20_audit["worktree_waiver_count"],
            "what": "Left red by D347 rather than moved. It cannot agree until this question is ruled on and, if the entry stands, the control is reset in the open.",
        },
        "options": _options(),
        "rollback": {
            "of_the_entry": "Delete the one ALLOWLIST entry keyed above from scripts/secret_scan.py (D347's reversal reverts its whole commit, which also restores the duplicate verifier-report copy that check-ci-observations refuses; deleting only the entry does not).",
            "effect": "The scan refuses the `without_entry` findings again. No archived byte, rule, pattern or history waiver changes.",
            "of_this_packet": "Delete this directory, scripts/d347_allowlist_owner_packet.py and tests/test_d347_allowlist_owner_packet.py. Nothing imports them.",
        },
        "not_done_here": [
            "No ruling: approve, narrow and reject are all open.",
            "No edit to scripts/secret_scan.py, the allowlist, the archive, the wave-20 control or any pin.",
            "No full-history scan is run by this generator; it reads the work tree.",
        ],
    }


def yes(value: object) -> str:
    return "yes" if value else "no"


def _render(record: dict[str, Any]) -> str:
    e, o, wo, v, w, i, c = (record[k] for k in ("entry", "object", "without_entry", "value", "width", "integrity", "wave20_control"))
    m = o["manifest_row"] or {}
    lines = [
        "# D347 secret-scan allowlist entry: owner decision packet",
        "",
        f"Generated by `python3 scripts/d347_allowlist_owner_packet.py --write` from the committed bytes; every figure is in `{PACKET_JSON}` and none is typed here. `--check` refuses if either file is not what that command writes.",
        "",
        f"**State: {record['state']}.** {record['question']} No option is recommended. The secret-shaped string does not appear in this packet.",
        "",
        "## What the entry is",
        "",
        "| | |",
        "|---|---|",
        f"| decision entry | {record['decision_entry']['heading'].removeprefix('## ') if record['decision_entry']['heading'] else 'absent'} |",
        f"| entry present | {yes(e['present'])} |",
        f"| rule | `{e['rule']}` |",
        f"| path | `{e['path']}` |",
        f"| match digest | `{e['match_digest']}` ({e['match_digest_hex_chars']} hex characters of the SHA-256 of the value) |",
        f"| work-tree allowlist entries / history waivers / rules | {e['worktree_allowlist_entries']} / {e['history_waiver_entries']} / {e['rules']} |",
        "",
        f"Reason as committed: {e['reason']}",
        "",
        "## The bytes it covers",
        "",
        "| | |",
        "|---|---|",
        f"| object | `{o['path']}` |",
        f"| bytes / SHA-256 | {o['bytes']} / `{o['sha256']}` |",
        f"| file name is the SHA-256 of the bytes | {yes(o['file_name_is_sha256_of_bytes'])} |",
        f"| git blob id | `{o['git_blob_id']}` |",
        f"| member | `{o['member']}`, {o['member_bytes']} bytes, SHA-256 `{o['member_sha256']}` |",
        f"| archive manifest row | {m.get('kind', 'absent')}: run {m.get('run_id')} ({m.get('run_conclusion')}) on `{m.get('run_head_branch')}` at `{m.get('run_head_sha')}`, artifact {m.get('artifact_id')}, retrieved {m.get('retrieved_utc')} |",
        f"| GitHub's artifact digest is the object's SHA-256 / manifest member digest agrees | {yes(m.get('artifact_digest_is_object_sha256'))} / {yes(m.get('member_sha256_agrees'))} |",
        "",
        "Tracked files that name the object: " + ", ".join(f"`{p}`" for p in record["object_cited_by"]) + ".",
        "",
        "## Evidence",
        "",
        "| | |",
        "|---|---|",
        f"| findings at this path with the entry | {record['with_entry']['findings']} |",
        f"| findings at this path without the entry | {wo['findings']} |",
        f"| their rules / digests | {', '.join(f'`{r}`' for r in wo['rules'])} / {', '.join(f'`{d}`' for d in wo['digests'])} |",
        f"| lines of the member | {', '.join(str(n) for n in wo['lines_in_member'])} |",
        f"| variable the value is assigned to | {', '.join(f'`{n}`' for n in wo['assigned_to_names'])} |",
        f"| pytest sections printing it | {'; '.join(wo['pytest_sections'])} |",
        f"| distinct values | {v['distinct_values']} |",
        f"| every value is {v['shape']} | {yes(v['every_value_has_that_shape'])} |",
        f"| `{v['generator_expression']}` in `{v['generator_file']}` | {v['generator_expression_occurrences']} occurrence(s) |",
        f"| other tracked files holding the value | {', '.join(f'`{p}`' for p in v['tracked_files_holding_it_elsewhere']) or 'none'} |",
        "",
        f"Limit: {v['limit']}",
        "",
        "## Scope",
        "",
        f"- Same bytes scanned under another path: {w['same_bytes_at_another_path_findings']} finding(s), refused.",
        f"- Another value at this path: {w['another_value_at_this_path_findings']} finding(s), refused; digests differ from the entry: {yes(w['another_value_digests_differ_from_entry'])}.",
        f"- {w['what']}",
        "",
        "## Risk",
        "",
        f"- {i['what']}",
        f"- Pre-commit hook runs secret-scan: {yes(i['pre_commit_runs_secret_scan'])}; release-hygiene: {yes(i['pre_commit_runs_release_hygiene'])}; check-evidence-archive: {yes(i['pre_commit_runs_check_evidence_archive'])}.",
        f"- Wave-20 control: the test pins {c['test_pins_worktree_waiver_count']} work-tree waiver(s); the committed audit records {c['committed_audit_worktree_waiver_count']} and narrow = {yes(c['committed_audit_narrow'])}; they agree: {yes(c['agrees'])}. {c['what']}",
        "",
        "## Options and what each requires",
        "",
    ]
    for option in record["options"]:
        lines += [f"### `{option['id']}`", "", option["what"], ""]
        lines += [f"- {step}" for step in option["requires_next"]]
        lines += [f"- Leaves open: {option['leaves_open']}", ""]
    r = record["rollback"]
    lines += [
        "## Rollback",
        "",
        f"- Of the entry: {r['of_the_entry']}",
        f"- Effect: {r['effect']}",
        f"- Of this packet: {r['of_this_packet']}",
        "",
        "## Not done here",
        "",
        *[f"- {item}" for item in record["not_done_here"]],
        "",
        f"{record['state']}.",
        "",
    ]
    return "\n".join(lines)


def _outputs(root: Path) -> dict[str, str]:
    record = build(root)
    return {PACKET_JSON: json.dumps(record, indent=2, sort_keys=True) + "\n", PACKET_MD: _render(record)}


def write(root: Path = _REPO_ROOT) -> None:
    for rel, content in _outputs(root).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(content)
        print(f"d347-allowlist-owner-packet: wrote {rel}")


def check(root: Path = _REPO_ROOT) -> list[str]:
    return [
        f"{rel} is not what `python3 scripts/d347_allowlist_owner_packet.py --write` writes"
        for rel, content in _outputs(root).items()
        if not (root / rel).is_file() or (root / rel).read_text() != content
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.write:
        write(_REPO_ROOT)
    else:
        findings = check(_REPO_ROOT)
        for finding in findings:
            print(f"d347-allowlist-owner-packet: {finding}", file=sys.stderr)
        if findings:
            return 1
        print("d347-allowlist-owner-packet: the committed packet is what the generator writes.")
    print(f"d347-allowlist-owner-packet: {STATE}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
