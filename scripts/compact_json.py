"""Rewrite one JSON file in its compact deterministic form, preserving every value.

Dated machine-comparison evidence can cross the tracked-file size cap through indentation
alone. This script is deliberately small and semantic-preserving: it parses the whole file,
fails closed if it is not one JSON value, and writes the same value with sorted keys, no
insignificant whitespace, minimal separators, and one trailing newline. It is not a filter and drops no row,
field, digit or ordering information carried by the JSON value itself.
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    try:
        before = args.path.read_text()
        after = compact_text(before)
    except (OSError, json.JSONDecodeError) as exc:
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
