"""Harvest and classify the second wave-21 post-delete rehearsal interruption.

The wave-21 integration report said a second full post-delete rehearsal was running at the
final integration head. The wave-21 verifier later found no live process, an empty stdout
file, no keep-log, no rewritten followup record, and only the abandoned scratch tree. This
script preserves that ephemeral state before any retake and renders a machine-readable
classification from the committed harvest bytes:

    python3 scripts/waiver_second_interruption_evidence.py --harvest
    python3 scripts/waiver_second_interruption_evidence.py --write
    python3 scripts/waiver_second_interruption_evidence.py --check

`--harvest` is the only mode that reads `/tmp` or runs read-only git/process inspection. It
never starts or reruns a rehearsal, writes no rehearsal or validation content in the scratch
tree, and refuses to overwrite an existing harvest. `--write` and `--check` read only committed
repository files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
OBSERVATIONS = Path("docs/observations/waiver-rehearsal")
HARVEST_PATH = OBSERVATIONS / "w21-second-interrupted-harvest.json"
OUT_PATH = OBSERVATIONS / "w21-second-interrupted-run.json"
STDOUT_COPY = OBSERVATIONS / "w21-second-interrupted-followup-rehearsal.out"
PREFLIGHT_COPY = OBSERVATIONS / "w21-second-interrupted-preflight.out"

EXTERNAL_SCRATCH = Path("/tmp/vernier-waiver-removal-n2n17uwb")
EXTERNAL_STDOUT = Path("/tmp/w21-followup-rehearsal-second.out")
EXTERNAL_KEEP_LOG = Path("/tmp/w21-waiver-preflight3.log")
EXTERNAL_PREFLIGHT = Path("/tmp/w21-preflight3.out")
REPORTED_PIDS = (1386636, 1419920)
FINAL_INTEGRATION_HEAD = "57f460fb3a802855eb807810be62fdbbe6125ee1"
POST_REMOVAL_COMMIT = "5c663d2d892dadb09c98e167d2f66e6454dbb8de"
FOLLOWUP_RECORDS = (Path("docs/HISTORY-WAIVER-FOLLOWUP.json"), Path("docs/HISTORY-WAIVER-FOLLOWUP.md"))
SCRATCH_FILES = (
    Path("docs/HISTORY-WAIVER-FOLLOWUP.json"),
    Path("docs/HISTORY-WAIVER-FOLLOWUP.md"),
    Path("docs/POSTDELETE-EXECUTION-READINESS.json"),
    Path("docs/POSTDELETE-EXECUTION-READINESS.md"),
    Path("space/public/data/stats.json"),
)
SCHEMA = "vernier.waiver_second_interrupted_rehearsal_evidence/1"
HARVEST_SCHEMA = "vernier.waiver_second_interrupted_rehearsal_harvest/1"


class HarvestError(RuntimeError):
    """The ephemeral harvest cannot be taken without guessing."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def iso_mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def file_facts(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False}
    facts: dict[str, Any] = {
        "path": str(path),
        "exists": True,
        "kind": "file" if path.is_file() else "directory" if path.is_dir() else "other",
        "mtime_utc": iso_mtime(path),
    }
    if path.is_file():
        data = path.read_bytes()
        facts.update({"bytes": len(data), "sha256": sha256_bytes(data)})
    return facts


def git_text(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise HarvestError(f"git -C {repo} {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def git_bytes(repo: Path, *args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    if done.returncode != 0:
        raise HarvestError(f"git -C {repo} {' '.join(args)} failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def process_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            raw_parts = [part for part in (proc / "cmdline").read_bytes().split(b"\0") if part]
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if not raw_parts:
            continue
        parts = [part.decode("utf-8", errors="replace") for part in raw_parts]
        cmdline = " ".join(parts)
        try:
            cwd = (proc / "cwd").resolve()
            scratch_match = cwd == EXTERNAL_SCRATCH or EXTERNAL_SCRATCH in cwd.parents
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            scratch_match = False
        script_arg = any(part.endswith("history_waiver_followup.py") for part in parts)
        rehearsal_arg = any(part == "rehearse-removal" for part in parts)
        rehearsal_match = script_arg and rehearsal_arg
        if scratch_match or rehearsal_match:
            rows.append({"pid": int(proc.name), "cmdline": cmdline, "matched": "scratch-cwd" if scratch_match else "rehearsal-command"})
    return sorted(rows, key=lambda row: int(row["pid"]))


def reported_pid_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pid in REPORTED_PIDS:
        proc = Path("/proc") / str(pid)
        row: dict[str, Any] = {"pid": pid, "proc_exists": proc.exists()}
        if proc.exists():
            try:
                row["cmdline"] = (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", errors="replace").strip()
            except (FileNotFoundError, PermissionError, ProcessLookupError) as exc:
                row["cmdline_error"] = str(exc)
        rows.append(row)
    return rows


def scratch_state() -> dict[str, Any]:
    state: dict[str, Any] = {"path": str(EXTERNAL_SCRATCH), "exists": EXTERNAL_SCRATCH.exists()}
    if not EXTERNAL_SCRATCH.exists():
        return state
    work = EXTERNAL_SCRATCH / "work"
    remote = EXTERNAL_SCRATCH / "remote.git"
    state["top_level"] = {child.name: file_facts(child) for child in sorted(EXTERNAL_SCRATCH.iterdir(), key=lambda p: p.name)}
    if not work.exists():
        state["work"] = {"exists": False}
        return state
    log_lines: list[dict[str, Any]] = []
    raw_log = git_text(work, "log", "-5", "--format=%H%x00%ct%x00%s")
    for line in raw_log.splitlines():
        commit, commit_time, subject = line.split("\0", 2)
        log_lines.append({"commit": commit, "committer_unixtime": int(commit_time), "subject": subject})
    status = git_text(work, "status", "--porcelain=v1")
    state["work"] = {
        "exists": True,
        "git_head": git_text(work, "rev-parse", "HEAD").strip(),
        "git_head_parent": git_text(work, "rev-parse", "HEAD^").strip(),
        "branch": git_text(work, "branch", "--show-current").strip(),
        "status_porcelain": status,
        "worktree_clean": status == "",
        "recent_log": log_lines,
        "git_metadata": {
            "index": file_facts(work / ".git" / "index"),
            "HEAD": file_facts(work / ".git" / "HEAD"),
        },
        "files": {str(rel): file_facts(work / rel) for rel in SCRATCH_FILES},
    }
    state["remote"] = {"exists": remote.exists()}
    if remote.exists():
        state["remote"].update(
            {
                "git_head": git_text(remote, "rev-parse", "HEAD").strip(),
                "head_file": file_facts(remote / "HEAD"),
                "config": file_facts(remote / "config"),
            }
        )
    return state


def integration_record_state(root: Path) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for rel in FOLLOWUP_RECORDS:
        worktree = (root / rel).read_bytes()
        committed = git_bytes(root, "show", f"HEAD:{rel}")
        status = git_text(root, "status", "--porcelain=v1", "--", str(rel))
        rows[str(rel)] = {
            "worktree": {"bytes": len(worktree), "sha256": sha256_bytes(worktree)},
            "head": {"bytes": len(committed), "sha256": sha256_bytes(committed)},
            "worktree_matches_head": worktree == committed,
            "git_status_porcelain": status,
        }
    return rows


def copy_once(source: Path, target: Path) -> None:
    if target.exists():
        raise HarvestError(f"refusing to overwrite preserved evidence: {target}")
    if not source.exists():
        raise HarvestError(f"required external evidence is missing: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def harvest(root: Path) -> None:
    targets = (root / HARVEST_PATH, root / STDOUT_COPY, root / PREFLIGHT_COPY)
    existing = [str(path.relative_to(root)) for path in targets if path.exists()]
    if existing:
        raise HarvestError("refusing to overwrite an existing harvest: " + ", ".join(existing))
    copy_once(EXTERNAL_STDOUT, root / STDOUT_COPY)
    copy_once(EXTERNAL_PREFLIGHT, root / PREFLIGHT_COPY)
    record = {
        "schema": HARVEST_SCHEMA,
        "harvested_by": "python3 scripts/waiver_second_interruption_evidence.py --harvest",
        "harvested_at_utc": utc_now(),
        "integration_head_expected": FINAL_INTEGRATION_HEAD,
        "post_removal_commit_expected": POST_REMOVAL_COMMIT,
        "external_paths": {
            "stdout": file_facts(EXTERNAL_STDOUT),
            "keep_log": file_facts(EXTERNAL_KEEP_LOG),
            "preflight": file_facts(EXTERNAL_PREFLIGHT),
            "scratch": file_facts(EXTERNAL_SCRATCH),
        },
        "preserved_copies": {
            "stdout": {"path": str(STDOUT_COPY), **file_facts(root / STDOUT_COPY)},
            "preflight": {"path": str(PREFLIGHT_COPY), **file_facts(root / PREFLIGHT_COPY)},
        },
        "processes": {
            "inspection": "scan /proc for a process whose cwd is inside the scratch tree, or exact argv entries naming history_waiver_followup.py together with rehearse-removal; no broad process control or signal is used",
            "matching_rows": process_rows(),
            "reported_pids": reported_pid_rows(),
        },
        "scratch": scratch_state(),
        "integration_tree": {
            "root": str(root),
            "git_head": git_text(root, "rev-parse", "HEAD").strip(),
            "followup_records": integration_record_state(root),
        },
    }
    path = root / HARVEST_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def load_harvest(root: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((root / HARVEST_PATH).read_text()))


def copy_facts(root: Path, rel: Path) -> dict[str, Any]:
    data = (root / rel).read_bytes()
    return {"path": str(rel), "bytes": len(data), "sha256": sha256_bytes(data)}


def build(root: Path) -> dict[str, Any]:
    harvest_record = load_harvest(root)
    stdout_facts = copy_facts(root, STDOUT_COPY)
    preflight_facts = copy_facts(root, PREFLIGHT_COPY)
    harvest_copy = harvest_record["preserved_copies"]
    external = harvest_record["external_paths"]
    scratch = harvest_record["scratch"]
    work = scratch.get("work", {})
    processes = harvest_record["processes"]
    followups = harvest_record["integration_tree"]["followup_records"]
    conditions = {
        "harvest_schema_is_exact": harvest_record["schema"] == HARVEST_SCHEMA,
        "harvested_by_declared_generator": harvest_record["harvested_by"] == "python3 scripts/waiver_second_interruption_evidence.py --harvest",
        "stdout_copy_is_byte_exact": stdout_facts["sha256"] == harvest_copy["stdout"]["sha256"] and stdout_facts["bytes"] == harvest_copy["stdout"]["bytes"],
        "stdout_is_empty": stdout_facts["bytes"] == 0 and external["stdout"].get("bytes") == 0,
        "preflight_copy_is_byte_exact": preflight_facts["sha256"] == harvest_copy["preflight"]["sha256"] and preflight_facts["bytes"] == harvest_copy["preflight"]["bytes"],
        "keep_log_was_absent": external["keep_log"]["exists"] is False,
        "no_matching_live_process_at_harvest": processes["matching_rows"] == [],
        "reported_pids_were_absent": all(row["proc_exists"] is False for row in processes["reported_pids"]),
        "scratch_was_present": scratch.get("exists") is True and work.get("exists") is True,
        "scratch_head_is_the_post_removal_commit": work.get("git_head") == POST_REMOVAL_COMMIT,
        "post_removal_parent_is_the_final_integration_head": work.get("git_head_parent") == FINAL_INTEGRATION_HEAD,
        "scratch_worktree_was_clean_at_harvest": work.get("worktree_clean") is True,
        "integration_tree_was_the_final_head": harvest_record["integration_tree"]["git_head"] == FINAL_INTEGRATION_HEAD,
        "followup_record_json_was_not_rewritten": followups[str(FOLLOWUP_RECORDS[0])]["worktree_matches_head"] is True and followups[str(FOLLOWUP_RECORDS[0])]["git_status_porcelain"] == "",
        "followup_record_md_was_not_rewritten": followups[str(FOLLOWUP_RECORDS[1])]["worktree_matches_head"] is True and followups[str(FOLLOWUP_RECORDS[1])]["git_status_porcelain"] == "",
    }
    interrupted = all(conditions.values())
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/waiver_second_interruption_evidence.py --write",
        "harvest_file": {
            "path": str(HARVEST_PATH),
            "sha256": sha256_bytes((root / HARVEST_PATH).read_bytes()),
            "bytes": len((root / HARVEST_PATH).read_bytes()),
            "origin": "harvested from /tmp/vernier-waiver-removal-n2n17uwb and the three /tmp/w21-* files before any retake in this lane",
        },
        "evidence_files": {
            "stdout_copy": stdout_facts | {"origin": str(EXTERNAL_STDOUT)},
            "preflight_copy": preflight_facts | {"origin": str(EXTERNAL_PREFLIGHT)},
        },
        "harvested_at_utc": harvest_record["harvested_at_utc"],
        "parse": {
            "condition_count": len(conditions),
            "conditions": conditions,
            "keep_log_path": str(EXTERNAL_KEEP_LOG),
            "scratch_path": str(EXTERNAL_SCRATCH),
            "post_removal_commit": POST_REMOVAL_COMMIT,
            "final_integration_head": FINAL_INTEGRATION_HEAD,
        },
        "classification": "interrupted_before_completion" if interrupted else "unclassified_preserved_bytes",
        "reading": {
            "positive_completion": False,
            "negative_completion": False,
            "completed_record_written": False,
            "count_as_a_run_under_d149_or_d211": False,
            "evidence_kind": "interruption",
        },
        "what_the_evidence_shows": [
            "the second wave-21 rehearsal stdout copy is byte-exact and empty",
            "the keep-log path printed by the preflight did not exist at harvest time",
            "no live process working inside the scratch tree or exact rehearsal command existed at harvest time, and the two report-named PIDs were absent",
            "the abandoned scratch work tree was at the post-removal commit whose parent is the final wave-21 integration head",
            "the integration tree's two followup-record files still byte-matched HEAD at harvest time, so no completed record had been rewritten there",
        ],
        "what_the_evidence_does_not_show": [
            "a finished positive post-delete rehearsal",
            "a finished negative post-delete rehearsal",
            "the complete validation output, which the interrupted parent process never wrote to the keep-log",
            "whether the rehearsal would have held or not held had it completed",
        ],
        "preservation_rule": "Keep the harvest, empty stdout copy and preflight copy as interruption evidence; never count this attempt as a completed DOES-NOT-HOLD run, a passed rehearsal, or a rehearsal outcome under either owner rule",
        "retake_consequence": "A future full post-delete rehearsal remains required in close order at the then-current content head; this interruption neither excuses nor negatively completes that retake",
    }


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def check(root: Path) -> list[str]:
    problems: list[str] = []
    for rel in (HARVEST_PATH, STDOUT_COPY, PREFLIGHT_COPY):
        if not (root / rel).exists():
            problems.append(f"{rel} is missing")
    if problems:
        return problems
    path = root / OUT_PATH
    expected = render_json(build(root))
    if not path.exists():
        return [f"{OUT_PATH} is missing"]
    if path.read_text() != expected:
        problems.append(f"{OUT_PATH} is not what the generator writes from {HARVEST_PATH} and the preserved copies")
        return problems
    record = json.loads(path.read_text())
    if record["classification"] != "interrupted_before_completion":
        problems.append("the preserved second wave-21 attempt is not classified as interrupted before completion")
    failed_conditions = sorted(name for name, ok in record["parse"]["conditions"].items() if ok is not True)
    if failed_conditions:
        problems.append("interruption conditions do not all hold: " + ", ".join(failed_conditions))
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
    group.add_argument("--harvest", action="store_true")
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.harvest:
        try:
            harvest(root)
        except HarvestError as exc:
            print(f"waiver-second-interruption-evidence: could not harvest: {exc}", file=sys.stderr)
            return 2
        print(f"waiver-second-interruption-evidence: harvested {HARVEST_PATH} and preserved copies")
        return 0
    if args.write:
        write(root)
        print(f"waiver-second-interruption-evidence: wrote {OUT_PATH}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"waiver-second-interruption-evidence: {problem}")
    if not problems:
        print("waiver-second-interruption-evidence: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
