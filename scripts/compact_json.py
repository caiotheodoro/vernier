"""Rewrite one JSON file in its compact deterministic form, preserving every value.

Dated machine-comparison evidence can cross the tracked-file size cap through indentation
alone. This script is deliberately small and semantic-preserving: it parses the whole file,
fails closed if it is not one JSON value, and writes the same value with sorted keys, no
insignificant whitespace, minimal separators, and one trailing newline. It is not a filter and drops no row,
field, digit or ordering information carried by the JSON value itself.

With `--standing-by-reason`, one dated comparison's long `standing_findings` list is instead
carried as a reason-to-paths table. That is still ordinary standalone JSON and is lossless:
`load_with_standing` refuses a malformed table and otherwise reconstructs the original sorted
list exactly. The inversion is used because thousands of different paths repeat a small number
of gate explanations; repeating each explanation with each path needlessly crosses the release
size cap.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def compact_text(text: str) -> str:
    """The same JSON value in the repository's compact deterministic representation."""
    payload: Any = json.loads(text)
    # `indent=0` keeps the line-oriented object shape reviewable while dropping indentation
    # whitespace. This is a representation compromise, not a lossy compression format.
    return json.dumps(payload, indent=0, sort_keys=True, separators=(",", ":")) + "\n"


STANDING_FORMAT = "path-list-by-reason/1"


def _invert_standing(rows: list[str]) -> dict[str, list[str]]:
    """Group `path: reason` rows by reason, refusing a row the inversion cannot represent."""
    grouped: dict[str, list[str]] = {}
    for row in rows:
        if not isinstance(row, str):
            raise ValueError("standing_findings carries a non-string row")
        path, separator, reason = row.partition(": ")
        if not separator or not path or not reason:
            raise ValueError(f"standing_findings row is not `path: reason`: {row[:100]}")
        grouped.setdefault(reason, []).append(path)
    return {reason: sorted(paths) for reason, paths in sorted(grouped.items())}


def _restore_standing(grouped: Any) -> list[str]:
    """Rebuild the original sorted `standing_findings` list, with malformed input a failure."""
    if not isinstance(grouped, dict):
        raise ValueError("standing_findings_by_reason is not an object")
    rows: list[str] = []
    for reason, paths in grouped.items():
        if not isinstance(reason, str) or not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
            raise ValueError("standing_findings_by_reason maps a non-string reason or non-string path list")
        rows.extend(f"{path}: {reason}" for path in paths)
    if len(rows) != len(set(rows)):
        raise ValueError("standing_findings_by_reason carries a duplicate finding")
    return sorted(rows)


def compact_standing_by_reason_text(text: str) -> str:
    """Compact a dated comparison with its standing findings inverted, exactly reversibly."""
    payload: Any = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("--standing-by-reason expects a JSON object")
    standing = payload.get("standing_findings")
    if not isinstance(standing, list):
        if isinstance(standing, dict) and standing.get("format") == STANDING_FORMAT:
            _restore_standing(standing.get("by_reason"))
            return compact_text(text)
        raise ValueError("--standing-by-reason expects an object with a standing_findings list")
    grouped = _invert_standing(standing)
    if _restore_standing(grouped) != standing:
        raise ValueError("the standing-findings inversion did not round-trip exactly")
    payload["standing_findings"] = {"format": STANDING_FORMAT, "by_reason": grouped}
    return compact_text(json.dumps(payload, sort_keys=True))


def load_with_standing(path: Path) -> dict[str, Any]:
    """Load a dated comparison, restoring an inverted standing-findings table when present."""
    payload: Any = json.loads(path.read_text())
    if not isinstance(payload, dict):
        raise ValueError(f"{path} is not a JSON object")
    standing = payload.get("standing_findings")
    if isinstance(standing, list):
        return payload
    if not isinstance(standing, dict) or standing.get("format") != STANDING_FORMAT:
        raise ValueError(f"{path} carries no recognised standing_findings representation")
    payload["standing_findings"] = _restore_standing(standing.get("by_reason"))
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("path", type=Path)
    parser.add_argument("--standing-by-reason", action="store_true", help="invert standing_findings losslessly before compacting")
    args = parser.parse_args(argv)
    try:
        before = args.path.read_text()
        after = compact_standing_by_reason_text(before) if args.standing_by_reason else compact_text(before)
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
