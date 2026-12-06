"""Preserve the wave-20 terminated waiver rehearsal as interruption evidence.

The wave-20 integration left `/tmp/w20-waiver-followup-rehearse.log` behind after `make
waiver-followup-rehearse` was terminated. Those bytes are copied byte-for-byte beside this
artifact. This script reads only the committed copy and writes a small machine-readable
classification: the preserved attempt is interrupted evidence, not a completed positive or
negative rehearsal and not a run usable under the waiver-rule comparisons.

    python3 scripts/waiver_interruption_evidence.py --write
    python3 scripts/waiver_interruption_evidence.py --check

Writing is deterministic and runs no rehearsal, test suite, network operation or subprocess.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = Path("docs/observations/waiver-rehearsal/w20-interrupted-waiver-followup-rehearse.log")
OUT_PATH = Path("docs/observations/waiver-rehearsal/w20-interrupted-run.json")
SCHEMA = "vernier.waiver_interrupted_rehearsal_evidence/1"
COMMAND = "python3 scripts/history_waiver_followup.py rehearse-removal --validate"
TERMINATED = re.compile(r"^make: \*\*\* \[Makefile:(\d+): waiver-followup-rehearse\] Terminated$")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(root: Path) -> dict[str, Any]:
    data = (root / LOG_PATH).read_bytes()
    text = data.decode("utf-8")
    lines = text.splitlines()
    terminated = [TERMINATED.match(line) for line in lines]
    terminated_lines = [int(match.group(1)) for match in terminated if match]
    completion_markers = [line for line in lines if "DOES NOT HOLD" in line or ": holds" in line]
    record_write_markers = [line for line in lines if "wrote docs/HISTORY-WAIVER-FOLLOWUP" in line]
    recognized_lines = sum(line == COMMAND for line in lines) + len(terminated_lines)
    interrupted = bool(lines) and lines[0] == COMMAND and len(terminated_lines) == 1 and recognized_lines == len(lines) and not completion_markers and not record_write_markers
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/waiver_interruption_evidence.py --write",
        "evidence_file": {
            "path": str(LOG_PATH),
            "sha256": sha256_bytes(data),
            "bytes": len(data),
            "origin": "harvested byte-for-byte from /tmp/w20-waiver-followup-rehearse.log before that external file can be lost",
        },
        "parse": {
            "line_count": len(lines),
            "command_lines": sum(line == COMMAND for line in lines),
            "make_terminated_lines": len(terminated_lines),
            "makefile_line_in_terminated_message": terminated_lines[0] if terminated_lines else None,
            "completion_marker_lines": len(completion_markers),
            "record_write_marker_lines": len(record_write_markers),
            "unrecognized_lines": len(lines) - recognized_lines,
        },
        "classification": "interrupted_before_completion" if interrupted else "unclassified_preserved_bytes",
        "reading": {
            "positive_completion": False,
            "negative_completion": False,
            "completed_record_written": False,
            "count_as_a_run_under_d149_or_d211": False,
            "evidence_kind": "interruption",
        },
        "what_the_bytes_show": [
            "the exact make recipe line that started the post-delete rehearsal",
            "make reporting `Terminated` for the waiver-followup-rehearse target",
            "no completed harness verdict and no line saying that the followup record was written",
        ],
        "what_the_bytes_do_not_show": [
            "how far the scratch rehearsal or its validation progressed",
            "whether the rehearsal would have held or not held",
            "a finished positive or negative post-delete rehearsal",
        ],
        "preservation_rule": "Keep these bytes as interruption evidence; never count them as a completed DOES-NOT-HOLD run, a passed rehearsal, or a rehearsal outcome under either owner rule",
        "retake_consequence": "The stale committed rehearsal still has to be retaken in close order on final integration content; this interruption neither excuses nor negatively completes that retake",
    }


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def check(root: Path) -> list[str]:
    path = root / OUT_PATH
    expected = render_json(build(root))
    if not path.exists():
        return [f"{OUT_PATH} is missing"]
    if path.read_text() != expected:
        return [f"{OUT_PATH} is not what the generator writes from {LOG_PATH}"]
    record = json.loads(path.read_text())
    problems: list[str] = []
    if record["classification"] != "interrupted_before_completion":
        problems.append("the preserved wave-20 bytes are not classified as interrupted before completion")
    reading = record["reading"]
    for key in ("positive_completion", "negative_completion", "completed_record_written", "count_as_a_run_under_d149_or_d211"):
        if reading[key] is not False:
            problems.append(f"reading.{key} is not false")
    if reading["evidence_kind"] != "interruption":
        problems.append("reading.evidence_kind is not interruption")
    return problems


def write(root: Path) -> None:
    path = root / OUT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_json(build(root)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        write(root)
        print(f"waiver-interruption-evidence: wrote {OUT_PATH}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"waiver-interruption-evidence: {problem}")
    if not problems:
        print("waiver-interruption-evidence: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
