"""Preserve the second wave-21 post-delete rehearsal attempt as interruption evidence.

The wave-21 integration report said the rehearsal was still running. The independent verifier
later found no live process, an empty stdout file, no keep-log, and no rewritten followup
record. Those are interruption facts, not a completed positive or negative rehearsal. This
script has three distinct modes so the ephemeral machine state and the durable classification
are not confused:

    python3 scripts/w21_interruption_evidence.py --harvest   # read the named /tmp state once
    python3 scripts/w21_interruption_evidence.py --write     # classify the committed harvest
    python3 scripts/w21_interruption_evidence.py --check     # committed classification is current

`--write` and `--check` are deterministic, offline and read only the committed harvest. They
run no rehearsal and treat neither the first wave-21 failure nor this interrupted second attempt
as success evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = Path("docs/observations/waiver-rehearsal")
HARVEST_PATH = EVIDENCE_DIR / "w21-second-rehearsal-interruption-harvest.json"
OUT_PATH = EVIDENCE_DIR / "w21-interrupted-run.json"
SCHEMA = "vernier.w21_interrupted_rehearsal_evidence/1"
HARVEST_SCHEMA = "vernier.w21_interrupted_rehearsal_harvest/1"
STDOUT = Path("/tmp/w21-followup-rehearsal-second.out")
KEEP_LOG = Path("/tmp/w21-waiver-preflight3.log")
SCRATCH = Path("/tmp/vernier-waiver-removal-n2n17uwb")
WORK = SCRATCH / "work"
FOLLOWUP_JSON = Path("docs/HISTORY-WAIVER-FOLLOWUP.json")
FOLLOWUP_MD = Path("docs/HISTORY-WAIVER-FOLLOWUP.md")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_fact(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False}
    data = path.read_bytes() if path.is_file() else b""
    stat = path.stat()
    return {
        "path": str(path),
        "exists": True,
        "is_file": path.is_file(),
        "bytes": len(data) if path.is_file() else None,
        "sha256": sha256_bytes(data) if path.is_file() else None,
        "mtime_ns": stat.st_mtime_ns,
    }


def _git(root: Path, *args: str) -> dict[str, Any]:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    return {"argv": list(args), "exit": done.returncode, "stdout": done.stdout, "stderr": done.stderr}


def _matching_processes() -> list[dict[str, Any]]:
    """Live processes naming this attempt's exact scratch/stdout/log paths, without touching them."""
    needles = (str(SCRATCH), str(STDOUT), str(KEEP_LOG))
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        cmdline = raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()
        rehearsal_shape = any(marker in cmdline for marker in ("history_waiver_followup.py", "waiver-followup-rehearse", "pytest"))
        if cmdline and rehearsal_shape and any(needle in cmdline for needle in needles):
            found.append({"pid": int(entry.name), "cmdline_sha256": sha256_bytes(cmdline.encode()), "matched_exact_attempt_path": True})
    return sorted(found, key=lambda row: row["pid"])


def harvest(root: Path) -> dict[str, Any]:
    """Read the ephemeral wave-21 machine state. This is evidence collection, not a verdict."""
    work_head = _git(WORK, "log", "-1", "--format=%H%x00%s") if WORK.is_dir() else {"exit": None, "stdout": "", "stderr": "scratch worktree absent", "argv": []}
    head_parts = work_head["stdout"].rstrip("\n").split("\x00", 1)
    status = _git(WORK, "status", "--porcelain=v1") if WORK.is_dir() else {"exit": None, "stdout": "", "stderr": "scratch worktree absent", "argv": []}
    scratch_followups = {
        "json": _file_fact(WORK / FOLLOWUP_JSON),
        "markdown": _file_fact(WORK / FOLLOWUP_MD),
    }
    canonical_at_harvest = {
        "json": _file_fact(root / FOLLOWUP_JSON),
        "markdown": _file_fact(root / FOLLOWUP_MD),
    }
    return {
        "schema": HARVEST_SCHEMA,
        "generated_by": "python3 scripts/w21_interruption_evidence.py --harvest",
        "harvested_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "integration_head_the_attempt_rehearsed": "57f460fb3a802855eb807810be62fdbbe6125ee1",
        "stdout": _file_fact(STDOUT),
        "keep_log": _file_fact(KEEP_LOG),
        "scratch": {
            "path": str(SCRATCH),
            "exists": SCRATCH.exists(),
            "work_exists": WORK.is_dir(),
            "head_commit": head_parts[0] if len(head_parts) == 2 and work_head["exit"] == 0 else None,
            "head_subject": head_parts[1] if len(head_parts) == 2 and work_head["exit"] == 0 else None,
            "status_porcelain": status["stdout"],
            "status_exit": status["exit"],
            "followup_files": scratch_followups,
        },
        "canonical_followup_files_at_harvest": canonical_at_harvest,
        "processes_matching_exact_attempt_paths": _matching_processes(),
        "collection_limits": [
            "this harvest cannot reconstruct CPU or process state before it was taken",
            "it preserves path-level evidence of incompletion; it does not infer where pytest stopped",
            "a clean scratch worktree is consistent with interruption because the harness rewrites the canonical record only after the rehearsal returns",
        ],
    }


def render_harvest(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _sha(record: dict[str, Any], *path: str) -> str | None:
    cur: Any = record
    for part in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur if isinstance(cur, str) else None


def build(root: Path) -> dict[str, Any]:
    harvest_path = root / HARVEST_PATH
    harvested = json.loads(harvest_path.read_text())
    if harvested.get("schema") != HARVEST_SCHEMA:
        raise ValueError(f"{HARVEST_PATH}: schema is not {HARVEST_SCHEMA}")
    stdout = harvested["stdout"]
    keep_log = harvested["keep_log"]
    scratch = harvested["scratch"]
    processes = harvested["processes_matching_exact_attempt_paths"]
    canonical = harvested["canonical_followup_files_at_harvest"]
    scratch_followups = scratch["followup_files"]
    stdout_empty = stdout.get("exists") is True and stdout.get("bytes") == 0
    keep_log_absent = keep_log.get("exists") is False
    no_process = processes == []
    no_record_rewrite = all(
        _sha(scratch_followups, kind, "sha256") == _sha(canonical, kind, "sha256")
        and _sha(scratch_followups, kind, "sha256") is not None
        for kind in ("json", "markdown")
    )
    scratch_post_removal = scratch.get("head_subject") == "secret-scan: remove the history waiver; its branch is deleted"
    clean_scratch = scratch.get("status_exit") == 0 and scratch.get("status_porcelain") == ""
    interrupted = all((stdout_empty, keep_log_absent, no_process, no_record_rewrite, scratch_post_removal, clean_scratch))
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/w21_interruption_evidence.py --write",
        "harvest_file": {
            "path": str(HARVEST_PATH),
            "sha256": sha256_bytes(harvest_path.read_bytes()),
            "harvested_at": harvested["harvested_at"],
        },
        "attempt": {
            "integration_head": harvested["integration_head_the_attempt_rehearsed"],
            "scratch_head_commit": scratch.get("head_commit"),
            "scratch_head_subject": scratch.get("head_subject"),
        },
        "observations": {
            "stdout_exists_and_is_empty": stdout_empty,
            "stdout_sha256": stdout.get("sha256"),
            "keep_log_absent": keep_log_absent,
            "no_live_process_matching_exact_attempt_paths_when_harvested": no_process,
            "scratch_head_is_the_post_removal_commit": scratch_post_removal,
            "scratch_worktree_clean_when_harvested": clean_scratch,
            "scratch_followup_record_not_rewritten": no_record_rewrite,
        },
        "classification": "interrupted_before_completion" if interrupted else "unclassified_preserved_harvest",
        "reading": {
            "positive_completion": False,
            "negative_completion": False,
            "completed_record_written": False,
            "count_as_a_run_under_d149_or_d211": False,
            "evidence_kind": "interruption",
        },
        "what_the_harvest_shows": [
            "the wrapper stdout existed and was empty",
            "the keep-log path the preflight printed was absent",
            "the scratch clone was left at the post-removal commit with no followup-record rewrite",
            "no live process naming this exact attempt's paths was present when the harvest was taken",
        ],
        "what_it_does_not_show": [
            "where inside the post-removal validation the process stopped",
            "whether the rehearsal would have held or not held",
            "a finished positive or negative post-delete rehearsal",
        ],
        "preservation_rule": "Keep this as interruption evidence; never count it as a completed DOES-NOT-HOLD run, a passed rehearsal, or a rehearsal outcome under either owner rule",
        "retake_consequence": "Harvesting this interruption is a precondition for an honest retake, not a substitute for the retake; the completed first wave-21 negative rehearsal remains separate negative evidence",
    }


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def write_harvest(root: Path) -> None:
    path = root / HARVEST_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_harvest(harvest(root)))


def write(root: Path) -> None:
    (root / OUT_PATH).write_text(render_json(build(root)))


def check(root: Path) -> list[str]:
    path = root / OUT_PATH
    if not path.exists():
        return [f"{OUT_PATH} is missing"]
    expected = render_json(build(root))
    if path.read_text() != expected:
        return [f"{OUT_PATH} is not what the generator writes from {HARVEST_PATH}"]
    record = json.loads(path.read_text())
    problems = []
    if record["classification"] != "interrupted_before_completion":
        problems.append("the preserved wave-21 second attempt is not classified as interrupted before completion")
    for key in ("positive_completion", "negative_completion", "completed_record_written", "count_as_a_run_under_d149_or_d211"):
        if record["reading"][key] is not False:
            problems.append(f"reading.{key} is not false")
    if record["reading"]["evidence_kind"] != "interruption":
        problems.append("reading.evidence_kind is not interruption")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--harvest", action="store_true", help="read the ephemeral /tmp state and rewrite the raw harvest input")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.harvest:
        write_harvest(root)
        print(f"w21-interruption-evidence: harvested {HARVEST_PATH}")
        return 0
    if args.write:
        write(root)
        print(f"w21-interruption-evidence: wrote {OUT_PATH}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"w21-interruption-evidence: {problem}")
    if not problems:
        print("w21-interruption-evidence: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
