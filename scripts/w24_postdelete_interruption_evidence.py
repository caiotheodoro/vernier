"""Harvest and classify the interrupted wave-24 post-delete rehearsal attempt.

The wave-24 heavyweight worker branch was rejected as non-evidence because it carried no
completed rehearsal outcome. Its abandoned scratch rehearsal tree was still present under
`/tmp` at the start of the wave-25 retake lane. This script preserves that ephemeral state
before any retake and renders a machine-readable classification from the committed harvest
bytes:

    python3 scripts/w24_postdelete_interruption_evidence.py --harvest
    python3 scripts/w24_postdelete_interruption_evidence.py --write
    python3 scripts/w24_postdelete_interruption_evidence.py --check

`--harvest` is the only mode that reads `/tmp` or runs read-only git/process inspection. It
never starts or reruns a rehearsal, writes no rehearsal or validation content in the scratch
tree, sends no signal to a process, and refuses to overwrite an existing harvest. `--write`
and `--check` read only committed repository files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
OBSERVATIONS = Path("docs/observations/waiver-rehearsal")
HARVEST_PATH = OBSERVATIONS / "w24-interrupted-harvest.json"
OUT_PATH = OBSERVATIONS / "w24-interrupted-run.json"
STATUS_COPY = OBSERVATIONS / "w24-interrupted-status-before-heavy.out"

EXTERNAL_SCRATCH = Path("/tmp/vernier-waiver-removal-ynau7lk2")
EXTERNAL_STATUS_BEFORE = Path("/tmp/postdelete-status-before-heavy")
ATTEMPT_HEAD = "3488200532c19464e22a365defb7c198c6b9d693"
WORKER_BRANCH = "hillclimb/w24/vernier-HEAVY_ALLOWED-postdelete-rehearsal-retake-afterrepairs"
WAIVED_BLOB = "6369911b794d47a14b1fc47b3594b9a0767d5f87"
FOLLOWUP_RECORDS = (Path("docs/HISTORY-WAIVER-FOLLOWUP.json"), Path("docs/HISTORY-WAIVER-FOLLOWUP.md"))
SCRATCH_FILES = (
    Path("docs/HISTORY-WAIVER-FOLLOWUP.json"),
    Path("docs/HISTORY-WAIVER-FOLLOWUP.md"),
    Path("docs/POSTDELETE-EXECUTION-READINESS.json"),
    Path("docs/POSTDELETE-EXECUTION-READINESS.md"),
    Path("docs/patches/history-waiver-removal.patch"),
    Path("space/public/data/stats.json"),
)
SCHEMA = "vernier.w24_postdelete_interrupted_rehearsal_evidence/1"
HARVEST_SCHEMA = "vernier.w24_postdelete_interrupted_rehearsal_harvest/1"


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


def refs(repo: Path) -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in git_text(repo, "for-each-ref", "--format=%(refname) %(objectname)").splitlines():
        ref, _, tip = line.partition(" ")
        rows[ref] = tip
    return rows


def blob_reachable_from_any_ref(repo: Path, blob: str) -> bool:
    """Whether the object traversal of every ref in `repo` contains `blob`.

    `--no-object-names` keeps this read small. Negative is exactly the fact the harvest
    needs. If positive, the caller records the attempt as unclassified rather than guessing
    which refs reach it; this script exists for the observed post-delete shape only.
    """
    done = subprocess.run(
        ["git", "-C", str(repo), "rev-list", "--objects", "--no-object-names", "--all"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise HarvestError(f"git -C {repo} rev-list --objects --all failed: {done.stderr.strip()}")
    return any(line.split(" ", 1)[0] == blob for line in done.stdout.splitlines())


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
    head = git_text(work, "rev-parse", "HEAD").strip()
    parents = git_text(work, "show", "-s", "--format=%P", "HEAD").strip().split()
    work_refs = refs(work)
    state["work"] = {
        "exists": True,
        "git_head": head,
        "git_head_parents": parents,
        "branch": git_text(work, "branch", "--show-current").strip(),
        "status_porcelain": status,
        "worktree_clean": status == "",
        "recent_log": log_lines,
        "refs_count": len(work_refs),
        "waived_blob_reachable_from_any_ref": blob_reachable_from_any_ref(work, WAIVED_BLOB),
        "git_metadata": {
            "index": file_facts(work / ".git" / "index"),
            "HEAD": file_facts(work / ".git" / "HEAD"),
        },
        "files": {str(rel): file_facts(work / rel) for rel in SCRATCH_FILES},
    }
    state["remote"] = {"exists": remote.exists()}
    if remote.exists():
        remote_refs = refs(remote)
        state["remote"].update(
            {
                "git_head": git_text(remote, "rev-parse", "HEAD").strip(),
                "refs_count": len(remote_refs),
                "under_test": remote_refs.get("refs/heads/under-test"),
                "waived_blob_reachable_from_any_ref": blob_reachable_from_any_ref(remote, WAIVED_BLOB),
                "worker_branch_ref": remote_refs.get(f"refs/heads/{WORKER_BRANCH}"),
                "head_file": file_facts(remote / "HEAD"),
                "config": file_facts(remote / "config"),
                "packed_refs": file_facts(remote / "packed-refs"),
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
    targets = (root / HARVEST_PATH, root / STATUS_COPY)
    existing = [str(path.relative_to(root)) for path in targets if path.exists()]
    if existing:
        raise HarvestError("refusing to overwrite an existing harvest: " + ", ".join(existing))
    copy_once(EXTERNAL_STATUS_BEFORE, root / STATUS_COPY)
    record = {
        "schema": HARVEST_SCHEMA,
        "harvested_by": "python3 scripts/w24_postdelete_interruption_evidence.py --harvest",
        "harvested_at_utc": utc_now(),
        "attempt_head_expected": ATTEMPT_HEAD,
        "worker_branch": WORKER_BRANCH,
        "waived_blob": WAIVED_BLOB,
        "external_paths": {
            "status_before": file_facts(EXTERNAL_STATUS_BEFORE),
            "scratch": file_facts(EXTERNAL_SCRATCH),
        },
        "preserved_copies": {
            "status_before": {"path": str(STATUS_COPY), **file_facts(root / STATUS_COPY)},
        },
        "processes": {
            "inspection": "scan /proc for a process whose cwd is inside the scratch tree, or exact argv entries naming history_waiver_followup.py together with rehearse-removal; no broad process control or signal is used",
            "matching_rows": process_rows(),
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
    status_facts = copy_facts(root, STATUS_COPY)
    harvest_copy = harvest_record["preserved_copies"]
    external = harvest_record["external_paths"]
    scratch = harvest_record["scratch"]
    work = scratch.get("work", {})
    remote = scratch.get("remote", {})
    processes = harvest_record["processes"]
    followups = harvest_record["integration_tree"]["followup_records"]
    recent_subjects = [row.get("subject") for row in work.get("recent_log", [])]
    passive_helper_prefixes = ("git cat-file --batch", "git check-ignore --no-index ")
    matching_rows = processes["matching_rows"]
    active_rehearsal_rows = [
        row
        for row in matching_rows
        if row["matched"] == "rehearsal-command" or not any(row["cmdline"].startswith(prefix) for prefix in passive_helper_prefixes)
    ]
    conditions = {
        "harvest_schema_is_exact": harvest_record["schema"] == HARVEST_SCHEMA,
        "harvested_by_declared_generator": harvest_record["harvested_by"] == "python3 scripts/w24_postdelete_interruption_evidence.py --harvest",
        "status_before_copy_is_byte_exact": status_facts["sha256"] == harvest_copy["status_before"]["sha256"] and status_facts["bytes"] == harvest_copy["status_before"]["bytes"],
        "status_before_is_empty": status_facts["bytes"] == 0 and external["status_before"].get("bytes") == 0,
        "no_active_rehearsal_process_at_harvest": active_rehearsal_rows == [],
        "scratch_was_present": scratch.get("exists") is True and work.get("exists") is True,
        "scratch_head_is_the_worker_attempt_head": work.get("git_head") == ATTEMPT_HEAD,
        "scratch_has_no_post_removal_commit": "secret-scan: remove the history waiver; its branch is deleted" not in recent_subjects,
        "scratch_worktree_was_clean_at_harvest": work.get("worktree_clean") is True,
        "scratch_remote_was_populated": remote.get("refs_count", 0) > 0,
        "scratch_remote_under_test_is_the_worker_attempt_head": remote.get("under_test") == ATTEMPT_HEAD,
        "waived_blob_reachable_from_no_scratch_remote_ref": remote.get("waived_blob_reachable_from_any_ref") is False,
        "waived_blob_reachable_from_no_scratch_work_ref": work.get("waived_blob_reachable_from_any_ref") is False,
        "integration_followup_record_json_was_not_rewritten": followups[str(FOLLOWUP_RECORDS[0])]["worktree_matches_head"] is True and followups[str(FOLLOWUP_RECORDS[0])]["git_status_porcelain"] == "",
        "integration_followup_record_md_was_not_rewritten": followups[str(FOLLOWUP_RECORDS[1])]["worktree_matches_head"] is True and followups[str(FOLLOWUP_RECORDS[1])]["git_status_porcelain"] == "",
    }
    interrupted = all(conditions.values())
    return {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/w24_postdelete_interruption_evidence.py --write",
        "harvest_file": {
            "path": str(HARVEST_PATH),
            "sha256": sha256_bytes((root / HARVEST_PATH).read_bytes()),
            "bytes": len((root / HARVEST_PATH).read_bytes()),
            "origin": "harvested from /tmp/vernier-waiver-removal-ynau7lk2 and /tmp/postdelete-status-before-heavy before any retake in this lane",
        },
        "evidence_files": {
            "status_before_copy": status_facts | {"origin": str(EXTERNAL_STATUS_BEFORE)},
        },
        "harvested_at_utc": harvest_record["harvested_at_utc"],
        "parse": {
            "condition_count": len(conditions),
            "conditions": conditions,
            "scratch_path": str(EXTERNAL_SCRATCH),
            "attempt_head": ATTEMPT_HEAD,
            "worker_branch": WORKER_BRANCH,
            "waived_blob": WAIVED_BLOB,
        },
        "classification": "interrupted_before_completion" if interrupted else "unclassified_preserved_bytes",
        "interruption_stage": "every scratch ref reaching the waived blob was deleted; no completed removal edit, scratch post-removal commit, validation record, or rewritten integration followup record is evidenced",
        "reading": {
            "positive_completion": False,
            "negative_completion": False,
            "completed_record_written": False,
            "count_as_a_run_under_d149_or_d211": False,
            "current_content_rehearsal": False,
            "evidence_kind": "interruption",
        },
        "what_the_evidence_shows": [
            "the zero-byte pre-heavy status file found beside the wave-24 scratch evidence is byte-preserved",
            "no exact rehearsal command or non-helper process working inside the scratch tree existed at harvest time; the only scratch-cwd rows harvested were passive git inspection helpers",
            "the abandoned scratch work tree was clean at the wave-24 worker attempt head, with no scratch post-removal commit in its recent log",
            "the scratch remote was populated and its under-test head was the wave-24 worker attempt head",
            "neither the scratch remote nor the scratch work clone had a ref from which the waived blob was reachable at harvest time",
            "the harvesting integration tree's two followup-record files byte-matched HEAD at harvest time; this is a clean-tree fact, not independent evidence about the now-absent wave-24 worker checkout",
        ],
        "what_the_evidence_does_not_show": [
            "a finished positive post-delete rehearsal",
            "a finished negative post-delete rehearsal",
            "validation output or a validation-log-v2 record",
            "whether the rehearsal would have held or not held had it completed",
            "a rehearsal of the wave-25 current content head; the attempt head is wave-24 worker content",
            "the state of the now-absent wave-24 worker checkout outside the committed worker head and abandoned scratch tree",
        ],
        "preservation_rule": "Keep the harvest and empty pre-heavy status copy as interruption evidence; never count this attempt as a completed DOES-NOT-HOLD run, a passed rehearsal, or a rehearsal outcome under either owner rule",
        "retake_consequence": "A future full post-delete rehearsal remains required in close order at the then-current content head; this interruption neither excuses nor negatively completes that retake",
    }


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def check(root: Path) -> list[str]:
    problems: list[str] = []
    for rel in (HARVEST_PATH, STATUS_COPY):
        if not (root / rel).exists():
            problems.append(f"{rel} is missing")
    if problems:
        return problems
    path = root / OUT_PATH
    expected = render_json(build(root))
    if not path.exists():
        return [f"{OUT_PATH} is missing"]
    if path.read_text() != expected:
        problems.append(f"{OUT_PATH} is not what the generator writes from {HARVEST_PATH} and the preserved copy")
        return problems
    record = json.loads(path.read_text())
    if record["classification"] != "interrupted_before_completion":
        problems.append("the preserved wave-24 attempt is not classified as interrupted before completion")
    failed_conditions = sorted(name for name, ok in record["parse"]["conditions"].items() if ok is not True)
    if failed_conditions:
        problems.append("interruption conditions do not all hold: " + ", ".join(failed_conditions))
    reading = record["reading"]
    for key in ("positive_completion", "negative_completion", "completed_record_written", "count_as_a_run_under_d149_or_d211", "current_content_rehearsal"):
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
            print(f"w24-postdelete-interruption-evidence: could not harvest: {exc}", file=sys.stderr)
            return 2
        print(f"w24-postdelete-interruption-evidence: harvested {HARVEST_PATH} and preserved copy")
        return 0
    if args.write:
        write(root)
        print(f"w24-postdelete-interruption-evidence: wrote {OUT_PATH}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"w24-postdelete-interruption-evidence: {problem}")
    if not problems:
        print("w24-postdelete-interruption-evidence: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
