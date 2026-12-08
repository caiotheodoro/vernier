"""Rewrite one JSON file in its compact deterministic form, preserving every value.

Dated machine-comparison evidence can cross the tracked-file size cap through indentation
alone, and the rules-1-22 comparison also carries thousands of repetitive standing findings
from the older gate. This script is deliberately small and semantic-preserving: it parses the
whole file, fails closed if it is not one JSON value, and writes sorted keys, no insignificant
whitespace, minimal separators, and one trailing newline. A plain list under
`standing_findings` is written in the tagged, JSON-native template encoding below; decoding
that encoding is part of the compaction check, so no row, field, digit or ordering information
is dropped. Anything the templates do not describe exactly remains verbatim.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

STANDING_ENCODING = "vernier.fuzz-standing-findings/1"
STANDING_TEMPLATES = {
    "0": "verbatim: {0}",
    "1": "{0}: tracked under data/ and not classified. Add it to REGISTERED or DERIVED in scripts/check_registered_boundaries.py: is it a registered record or post hoc?",
    "2": "{0}: boolean `{1}` is under a key not listed in DATED_BOOLEANS. A dated record states what a command observed; if that is what this is, add the key to the list in scripts/check_registered_boundaries.py",
    "3": "{0}:{1}: says `{2}`; the registered {3} record says `{4}` is {5}",
}
_UNCLASSIFIED_DATA = re.compile(
    r"(data/[^:]+): tracked under data/ and not classified\. Add it to REGISTERED or DERIVED in "
    r"scripts/check_registered_boundaries\.py: is it a registered record or post hoc\?"
)
_UNDATED_BOOLEAN = re.compile(
    r"(docs/[^:]+): boolean `(.+)` is under a key not listed in DATED_BOOLEANS\. A dated record states what a "
    r"command observed; if that is what this is, add the key to the list in scripts/check_registered_boundaries\.py"
)
_PROSE_REGISTERED = re.compile(
    r"(.+):(\d+): says `(.*)`; the registered (H\d+) record says `([^`]+)` is (true|false)"
)


def _findings_digest(findings: list[str]) -> str:
    canonical = json.dumps(findings, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def encode_standing_findings(findings: list[str]) -> dict[str, Any]:
    """Losslessly encode the repetitive standing-finding strings as JSON-native template rows."""
    rows: list[list[Any]] = []
    for text in findings:
        row: list[Any] = [0, text]
        if match := _UNCLASSIFIED_DATA.fullmatch(text):
            row = [1, match.group(1)]
        elif match := _UNDATED_BOOLEAN.fullmatch(text):
            row = [2, match.group(1), match.group(2)]
        elif match := _PROSE_REGISTERED.fullmatch(text):
            row = [3, match.group(1), int(match.group(2)), match.group(3), match.group(4), match.group(5), match.group(6) == "true"]
        rows.append(row)
    encoded: dict[str, Any] = {
        "encoding": STANDING_ENCODING,
        "count": len(findings),
        "sha256": _findings_digest(findings),
        "templates": STANDING_TEMPLATES,
        "rows": rows,
    }
    if decode_standing_findings(encoded) != findings:
        raise ValueError("standing-findings encoding is not a lossless round trip")
    return encoded


def decode_standing_findings(encoded: dict[str, Any]) -> list[str]:
    """Decode and validate the tagged standing-finding representation."""
    if encoded.get("encoding") != STANDING_ENCODING:
        raise ValueError("standing_findings has an unknown encoding")
    if encoded.get("templates") != STANDING_TEMPLATES:
        raise ValueError("standing_findings templates differ from the decoder")
    rows = encoded.get("rows")
    if not isinstance(rows, list):
        raise ValueError("standing_findings rows are not a list")
    findings: list[str] = []
    for row in rows:
        if not isinstance(row, list) or not row or not isinstance(row[0], int) or isinstance(row[0], bool):
            raise ValueError("standing_findings row is not a tagged list")
        kind, values = row[0], row[1:]
        if kind == 0 and len(values) == 1 and isinstance(values[0], str):
            text = values[0]
        elif kind == 1 and len(values) == 1 and isinstance(values[0], str):
            text = STANDING_TEMPLATES["1"].format(values[0])
        elif kind == 2 and len(values) == 2 and all(isinstance(value, str) for value in values):
            text = STANDING_TEMPLATES["2"].format(values[0], values[1])
        elif (
            kind == 3 and len(values) == 6 and isinstance(values[0], str) and isinstance(values[1], int)
            and not isinstance(values[1], bool) and all(isinstance(value, str) for value in values[2:5])
            and isinstance(values[5], bool)
        ):
            text = STANDING_TEMPLATES["3"].format(
                values[0], values[1], values[2], values[3], values[4], "true" if values[5] else "false"
            )
        else:
            raise ValueError("standing_findings row does not match its tag")
        findings.append(text)
    if encoded.get("count") != len(findings):
        raise ValueError("standing_findings count does not match its rows")
    if encoded.get("sha256") != _findings_digest(findings):
        raise ValueError("standing_findings digest does not match its rows")
    return findings


def plain_standing_findings(value: Any) -> list[str]:
    """A standing-findings field as the plain list it encodes, whether encoded or already plain."""
    if isinstance(value, list) and all(isinstance(row, str) for row in value):
        return value
    if isinstance(value, dict):
        return decode_standing_findings(value)
    raise ValueError("standing_findings is neither a plain string list nor the tagged encoding")


def compact_text(text: str) -> str:
    """The same information in the repository's compact deterministic representation."""
    payload: Any = json.loads(text)
    if isinstance(payload, dict) and isinstance(payload.get("standing_findings"), list):
        payload = dict(payload)
        payload["standing_findings"] = encode_standing_findings(payload["standing_findings"])
    elif isinstance(payload, dict) and isinstance(payload.get("standing_findings"), dict):
        decode_standing_findings(payload["standing_findings"])
    # `indent=0` keeps the line-oriented object shape reviewable while dropping indentation
    # whitespace. This is a representation compromise, not a lossy compression format.
    return json.dumps(payload, indent=0, sort_keys=True, separators=(",", ":")) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        before = args.path.read_text()
        after = compact_text(before)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"compact-json: REFUSING, {args.path}: {exc}", file=sys.stderr)
        return 2
    if before != after:
        args.path.write_text(after)
        print(f"compact-json: rewrote {args.path} in compact deterministic form")
    else:
        print(f"compact-json: {args.path} already compact")
    return 0


if __name__ == "__main__":
    sys.exit(main())
