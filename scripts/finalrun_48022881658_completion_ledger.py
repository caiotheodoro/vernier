"""Resumable evidence accretion for final wave-24 hosted run 48022881658.

The wave-24 independent verifier is authoritative here: run ``48022881658`` is the final-head
run of ``e4e4588b8c37f099ebd2997a7b29e67968bc5acc``. While GitHub says the run is unfinished,
it is neither red nor green and must not be written into the mutable run record, the append-only
red ledger, or the evidence archive as though it were finished. Once the run is terminal, the
evidence order is narrow and repeatable:

1. read the exact run and its jobs and require the expected final head;
2. retake the hosted-run record and its handoff status block;
3. take the strict red-ledger tail (whole-listing observation, append-only update, strict check)
   before any non-ledger commit obscures the ledger horizon;
4. close the wave-24 evidence archive from the two external wave-24 reports, which archives the
   reports byte-for-byte and observations of the runs they name;
5. archive the run's hosted validation-log artifact exactly as GitHub serves it;
6. run offline evidence checks. This never reruns validation and never triggers, reruns or
   cancels a hosted job.

``resume`` is the resumable controller. Its state lives in this checkout's git directory, not in
tracked evidence. Each mutating step is committed before the next begins, and an interrupted
step is either restored narrowly (with ``--resume-interrupted``) or refused. ``status`` is a
read-only network observation and may be repeated any number of times without advancing the
machine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
RUN_ID = 48022881658
FINAL_HEAD = "e4e4588b8c37f099ebd2997a7b29e67968bc5acc"
INTEGRATION_BRANCH = "hillclimb/w24-integrated-vernier"
WAVE = 24
REPORTS_DIR = Path("/home/ubuntu/repos/hillclimb-notes/w24-reports")
REPO = "caiotheodoro/vernier"
API = "https://api.github.com"
STATE_SCHEMA = "vernier.finalrun-48022881658-completion-ledger.v1"
STATE_DIR_NAME = "finalrun-48022881658-completion-ledger"
OUTCOME_DIR = Path("docs/observations/finalrun-48022881658-completion-ledger")
OUTCOME_JSON = OUTCOME_DIR / "validation-artifact-outcome.json"
TERMINAL_SUCCESS = "terminal-success"
TERMINAL_RED = "terminal-red"
UNFINISHED = "unfinished"
WRONG_HEAD = "wrong-head"
INCONSISTENT = "inconsistent"
COMPLETED_CONCLUSIONS = {"success", "failure", "cancelled", "timed_out", "action_required", "neutral", "skipped", "stale"}

Runner = Callable[[Path, tuple[str, ...]], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class Step:
    """One checkpointed unit. ``writes`` ending in `/` cover every path below that directory."""

    key: str
    commands: tuple[tuple[str, ...], ...]
    writes: tuple[str, ...] = ()
    commit_message: str | None = None
    why: str = ""


RUN_RECORD_WRITES = ("docs/CI-RUNS.json", "docs/CI-RUNS.md", "docs/HANDOFF.md")
LEDGER_WRITES = ("docs/CI-RED-HISTORY.json", "docs/CI-RED-HISTORY.md")
ARCHIVE_WRITE = "docs/archive/"


def steps(reports_dir: Path = REPORTS_DIR) -> tuple[Step, ...]:
    """The executable evidence order. The terminal observation itself is not a mutating step."""
    return (
        Step(
            "run-record",
            (
                (
                    "make",
                    "ci-runs-all",
                    f"BRANCH={INTEGRATION_BRANCH}",
                    f"CONTAINED_IN={INTEGRATION_BRANCH}",
                    f"HEAD_SHA={FINAL_HEAD}",
                ),
                ("make", "ci-runs-status"),
            ),
            RUN_RECORD_WRITES,
            "evidence: record final wave-24 hosted runs",
            "the mutable run record is retaken only after the exact final run is terminal",
        ),
        Step(
            "red-ledger",
            (
                ("make", "ci-red-history-observe"),
                ("make", "ci-red-history"),
                ("make", "check-ci-red-history", "STRICT=1"),
            ),
            LEDGER_WRITES,
            "evidence: ledger final wave-24 red runs",
            "the strict ledger tail is completed before archive commits move outside the ledger horizon",
        ),
        Step(
            "wave24-archive",
            (
                (
                    "make",
                    "evidence-archive-close",
                    f"WAVE={WAVE}",
                    f"REPORTS={reports_dir}",
                    f"ABOUT_BRANCH={INTEGRATION_BRANCH}",
                    f"ABOUT_COMMIT={FINAL_HEAD}",
                ),
            ),
            (ARCHIVE_WRITE, "docs/HANDOFF.md"),
            "evidence: archive wave-24 reports and run observations",
            "report bytes and observations of every run they name, including the terminal final run, are archived together",
        ),
        Step(
            "validation-log-artifact",
            (
                ("python3", "scripts/finalrun_48022881658_completion_ledger.py", "validation-artifact-outcome"),
                ("python3", "scripts/evidence_archive.py", "--render"),
            ),
            (ARCHIVE_WRITE, str(OUTCOME_DIR) + "/"),
            "evidence: record final wave-24 validation artifact outcome",
            "an acceptable zip is archived exactly as served; a rule-15 refusal is recorded as negative evidence rather than weakened",
        ),
        Step(
            "offline-checks",
            (
                ("python3", "scripts/check_ci_workflow.py"),
                ("python3", "scripts/ci_red_history.py", "--check"),
                ("python3", "scripts/evidence_archive.py", "--check"),
            ),
            (),
            None,
            "offline checks read the committed evidence; they are not validation-green evidence",
        ),
    )


class Refusal(Exception):
    def __init__(self, reasons: Sequence[str]):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def trim_job(job: Mapping[str, Any]) -> dict[str, Any]:
    """The job facts needed for a terminal gate; no person or log content is copied."""
    return {
        key: job.get(key)
        for key in ("id", "name", "status", "conclusion", "started_at", "completed_at")
    }


def trim_run(run: Mapping[str, Any], jobs: Sequence[Mapping[str, Any]], *, observed_at: str) -> dict[str, Any]:
    return {
        "schema": STATE_SCHEMA + ".observation",
        "observed_at": observed_at,
        "run": {
            key: run.get(key)
            for key in ("id", "head_branch", "head_sha", "status", "conclusion", "run_attempt", "created_at", "updated_at", "html_url")
        },
        "jobs": [trim_job(job) for job in sorted(jobs, key=lambda row: str(row.get("name")))],
    }


def classify_observation(observation: Mapping[str, Any]) -> str:
    """The only terminal gate. `completed` alone is never green; conclusion must also be exact."""
    run = observation.get("run")
    if not isinstance(run, Mapping):
        return INCONSISTENT
    if run.get("id") != RUN_ID or run.get("head_sha") != FINAL_HEAD or run.get("head_branch") != INTEGRATION_BRANCH:
        return WRONG_HEAD
    status = run.get("status")
    conclusion = run.get("conclusion")
    if status != "completed":
        return UNFINISHED
    if conclusion not in COMPLETED_CONCLUSIONS:
        return INCONSISTENT
    jobs = observation.get("jobs")
    if not isinstance(jobs, list) or any(not isinstance(job, Mapping) or job.get("status") != "completed" for job in jobs):
        return INCONSISTENT
    return TERMINAL_SUCCESS if conclusion == "success" else TERMINAL_RED


def terminal_refusal(observation: Mapping[str, Any]) -> str | None:
    state = classify_observation(observation)
    run_value = observation.get("run")
    run: Mapping[str, Any] = run_value if isinstance(run_value, Mapping) else {}
    if state == UNFINISHED:
        return f"run {RUN_ID} is `{run.get('status')}`; an unfinished run is neither red nor green, so no record, ledger or archive mutation is lawful"
    if state == WRONG_HEAD:
        return (
            f"the observation is for run/head/branch {run.get('id')}/{run.get('head_sha')}/{run.get('head_branch')}, "
            f"not exactly {RUN_ID}/{FINAL_HEAD}/{INTEGRATION_BRANCH}"
        )
    if state == INCONSISTENT:
        return "the terminal observation is internally incomplete or inconsistent; inspect GitHub's answer deliberately"
    return None


def _get_json(url: str) -> tuple[int, Any]:
    headers = {"User-Agent": "vernier-finalrun-completion-ledger (read-only)", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith(API + "/"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, None


def fetch_observation(*, get: Callable[[str], tuple[int, Any]] = _get_json, now: Callable[[], str] = utc_now) -> dict[str, Any]:
    """NETWORK, read-only: the exact run and its jobs. Nothing is triggered, rerun or cancelled."""
    code, run = get(f"{API}/repos/{REPO}/actions/runs/{RUN_ID}")
    if code != 200 or not isinstance(run, dict):
        raise Refusal([f"GitHub answered {code} for run {RUN_ID}; no observation was written"])
    code_jobs, jobs_payload = get(f"{API}/repos/{REPO}/actions/runs/{RUN_ID}/jobs?per_page=100")
    if code_jobs != 200 or not isinstance(jobs_payload, dict) or not isinstance(jobs_payload.get("jobs"), list):
        raise Refusal([f"GitHub answered {code_jobs} for the jobs of run {RUN_ID}; no observation was written"])
    return trim_run(run, jobs_payload["jobs"], observed_at=now())


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise Refusal([f"git {' '.join(args)} failed: {(done.stderr or done.stdout).strip()}"])
    return done.stdout.strip()


def _git_dir(repo: Path) -> Path:
    raw = _git(repo, "rev-parse", "--git-dir")
    path = Path(raw)
    return path if path.is_absolute() else (repo / path).resolve()


def state_dir(repo: Path) -> Path:
    return _git_dir(repo) / STATE_DIR_NAME


def state_path(repo: Path) -> Path:
    return state_dir(repo) / "state.json"


def observation_path(repo: Path) -> Path:
    return state_dir(repo) / "last-observation.json"


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically replace a gitdir JSON file; an interruption cannot leave half a state object."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_state(repo: Path) -> dict[str, Any]:
    path = state_path(repo)
    head = _git(repo, "rev-parse", "HEAD")
    if not path.is_file():
        return {"schema": STATE_SCHEMA, "run_id": RUN_ID, "final_head": FINAL_HEAD, "created_head": head, "steps": {}}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Refusal([f"{path} is not valid JSON; inspect or remove it deliberately"]) from exc
    if not isinstance(state, dict) or state.get("schema") != STATE_SCHEMA or state.get("run_id") != RUN_ID or state.get("final_head") != FINAL_HEAD:
        raise Refusal([f"{path} is not a {STATE_SCHEMA} state file for this exact run and head; not guessing at it"])
    state.setdefault("steps", {})
    return state


def save_state(repo: Path, state: Mapping[str, Any]) -> None:
    atomic_write_json(state_path(repo), state)


def subprocess_runner(repo: Path, argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(argv), cwd=repo, capture_output=True, text=True, check=False)


def _changed(repo: Path) -> list[str]:
    tracked = _git(repo, "diff", "--name-only", "HEAD", "--").splitlines()
    untracked = _git(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted(set(filter(None, tracked)) | set(filter(None, untracked)))


def _covered(path: str, writes: Sequence[str]) -> bool:
    return any(path == write or (write.endswith("/") and path.startswith(write)) for write in writes)


def _commit_exact(repo: Path, writes: Sequence[str], message: str) -> str | None:
    changed = _changed(repo)
    unexpected = sorted(path for path in changed if not _covered(path, writes))
    if unexpected:
        raise Refusal([f"the step changed files outside its declared writes ({', '.join(unexpected[:5])}); nothing is committed"])
    if not changed:
        return None
    _git(repo, "add", "--", *writes)
    if subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--quiet", "--"], check=False).returncode == 0:
        return None
    _git(repo, "commit", "-q", "-m", message, "--", *writes)
    return _git(repo, "rev-parse", "HEAD")


def _restore_writes(repo: Path, head: str, writes: Sequence[str]) -> None:
    """Restore only declared generated paths to the step's starting commit."""
    for write in writes:
        target = repo / write.rstrip("/")
        if write.endswith("/"):
            if target.exists():
                tracked = _git(repo, "ls-tree", "-r", "--name-only", head, "--", write.rstrip("/")).splitlines()
                subprocess.run(["git", "-C", str(repo), "checkout", head, "--", write.rstrip("/")], check=False, capture_output=True)
                current = {str(path) for path in target.rglob("*") if path.is_file()}
                allowed = {str(repo / row) for row in tracked}
                for extra in sorted(current - allowed):
                    Path(extra).unlink()
            continue
        if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{head}:{write}"], check=False, capture_output=True).returncode == 0:
            _git(repo, "checkout", head, "--", write)
        elif target.exists() or target.is_symlink():
            target.unlink()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _artifact_cache_payload(cache: Mapping[str, tuple[int, Any]], suffix: str) -> Any:
    for url, (_code, payload) in cache.items():
        if url.endswith(suffix):
            return payload
    return None


def _member_facts(data: bytes) -> dict[str, Any]:
    """Digest and boundary-line facts of an already served zip, without extracting it to disk."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import evidence_archive as ea  # noqa: PLC0415
    import validation_log_zip as vzip  # noqa: PLC0415

    facts, errors = ea.inspect_hosted_validation_log_zip(data)
    out: dict[str, Any] = {"zip_sha256": facts.get("zip_sha256"), "zip_bytes": facts.get("zip_bytes"), "rule15_internal_errors": errors}
    member = facts.get("member")
    if isinstance(member, dict):
        out["member"] = member
    payload, container_error = vzip.single_member_payload(data, ea.VALIDATION_LOG_MEMBER)
    if payload is not None:
        lines = payload.decode("utf-8", errors="replace").splitlines()
        out["member_text"] = {
            "first_line": lines[0] if lines else "",
            "last_line": lines[-1] if lines else "",
        }
    elif container_error:
        out["container_error"] = container_error
    return out


def validation_artifact_outcome(root: Path, *, now: str | None = None) -> dict[str, Any]:
    """NETWORK, read-only: archive an acceptable artifact or write exact negative evidence of refusal.

    This deliberately does not loosen rule 15. A cancelled validate job can leave a syntactically
    incomplete log; those bytes remain outside the content-addressed archive, while their digests,
    boundary lines and the archive rule's refusal are committed as the negative outcome. That rule-15 refusal is not validation success.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import evidence_archive as ea  # noqa: PLC0415

    retrieved = now or utc_now()
    cache: dict[str, tuple[int, Any]] = {}

    def caching_get(url: str, *, raw: bool = False) -> tuple[int, Any]:
        answer = ea._get(url, raw=raw)
        cache[url + ("#raw" if raw else "")] = answer
        return answer

    manifest = ea.load_manifest(root)
    existing = next(
        (
            entry
            for entry in manifest["objects"]
            if entry.get("kind") == ea.HOSTED_VALIDATION_LOG and str((entry.get("run") or {}).get("id")) == str(RUN_ID)
        ),
        None,
    )
    refusal: str | None = None
    archived_object: str | None = None
    outcome = "archived"
    if existing is not None:
        outcome = "already-archived"
        archived_object = str(existing.get("object"))
    else:
        try:
            archived_object = ea.observe_validation_log_artifact(root, RUN_ID, now=retrieved, get=caching_get)
        except SystemExit as exc:
            refusal = str(exc)
            outcome = "refused-rule15"

    run_payload = _artifact_cache_payload(cache, f"/actions/runs/{RUN_ID}") or {}
    jobs_payload = _artifact_cache_payload(cache, f"/actions/runs/{RUN_ID}/jobs?per_page=100") or {}
    artifacts_payload = _artifact_cache_payload(cache, f"/actions/runs/{RUN_ID}/artifacts?per_page=100") or {}
    zip_bytes: bytes | None = None
    zip_api: str | None = None
    artifact_meta: Any = None
    for url, (code, payload) in cache.items():
        if url.endswith("/zip#raw") and code == 200 and isinstance(payload, bytes):
            zip_bytes = payload
            zip_api = url.removesuffix("#raw")
        if "/actions/artifacts/" in url and not url.endswith("/zip#raw") and code == 200:
            artifact_meta = payload

    artifact_list = artifacts_payload.get("artifacts") if isinstance(artifacts_payload, dict) else []
    expected_name = f"{ea.VALIDATION_LOG_ARTIFACT_PREFIX}{FINAL_HEAD}"
    listed = [a for a in artifact_list or [] if isinstance(a, dict) and a.get("name") == expected_name]
    jobs = jobs_payload.get("jobs") if isinstance(jobs_payload, dict) else []
    validate_job = next((job for job in jobs or [] if isinstance(job, dict) and job.get("name") == "validate"), {})
    body: dict[str, Any] = {
        "schema": STATE_SCHEMA + ".validation-artifact-outcome",
        "recorded_utc": retrieved,
        "outcome": outcome,
        "run": {
            "id": RUN_ID,
            "head_branch": INTEGRATION_BRANCH,
            "head_sha": FINAL_HEAD,
            "status": run_payload.get("status") if isinstance(run_payload, dict) else None,
            "conclusion": run_payload.get("conclusion") if isinstance(run_payload, dict) else None,
            "validate_job": {
                "status": validate_job.get("status") if isinstance(validate_job, dict) else None,
                "conclusion": validate_job.get("conclusion") if isinstance(validate_job, dict) else None,
            },
        },
        "expected_artifact_name": expected_name,
        "matching_artifacts_in_listing": len(listed),
        "artifact_metadata": artifact_meta or (listed[0] if listed else None),
        "archive_object": archived_object,
        "archive_refusal": refusal,
        "negative_evidence_meaning": "a rule-15 refusal means the served bytes are not acceptable canonical validation-log evidence; it is not validation success and the bytes are not archived",
    }
    if zip_bytes is not None:
        body["served_zip"] = {"api": zip_api, **_member_facts(zip_bytes)}
    path = root / OUTCOME_JSON
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, body)
    return body



def order_problems() -> list[str]:
    """Pure control of the order this file claims to execute."""
    keys = [step.key for step in steps()]
    problems: list[str] = []
    required = ["run-record", "red-ledger", "wave24-archive", "validation-log-artifact", "offline-checks"]
    if keys != required:
        problems.append(f"the execution order is {keys!r}, not {required!r}")
    by_key = {step.key: step for step in steps()}
    ledger = by_key["red-ledger"].commands
    if [command[0] for command in ledger] != ["make", "make", "make"] or [command[1] for command in ledger] != [
        "ci-red-history-observe",
        "ci-red-history",
        "check-ci-red-history",
    ]:
        problems.append("the red-ledger step is not observe -> append-only update -> strict check")
    archive = by_key["wave24-archive"].commands[0]
    if archive[:2] != ("make", "evidence-archive-close") or f"ABOUT_COMMIT={FINAL_HEAD}" not in archive:
        problems.append("the archive step does not close wave 24 against the exact final head")
    artifact = by_key["validation-log-artifact"].commands[0]
    if artifact != ("python3", "scripts/finalrun_48022881658_completion_ledger.py", "validation-artifact-outcome"):
        problems.append("the hosted validation-log artifact step does not use the exact outcome recorder")
    if str(OUTCOME_DIR) + "/" not in by_key["validation-log-artifact"].writes:
        problems.append("the validation artifact outcome is outside the step's committed writes")
    if "validate" in {part for step in steps() for command in step.commands for part in command}:
        problems.append("the evidence machinery must never rerun validation")
    return problems


def plan_text() -> str:
    lines = [
        f"finalrun-completion-ledger: run {RUN_ID} on {FINAL_HEAD} ({INTEGRATION_BRANCH})",
        "terminal gate: exact completed run and completed jobs; an unfinished run causes no repository mutation",
        "then, in order:",
    ]
    for number, step in enumerate(steps(), start=1):
        lines.append(f"  {number}. {step.key}: {step.why}")
        for command in step.commands:
            lines.append(f"     $ {' '.join(command)}")
    lines.append("No step runs `make validate`, triggers a workflow, reruns a job, publishes, tags, uploads or opens a pull request.")
    return "\n".join(lines)


def _own_commit_completed(repo: Path, start_head: str, writes: Sequence[str], message: str) -> bool:
    """Whether interruption happened after this controller's exact commit but before state write."""
    if _changed(repo):
        return False
    if _git(repo, "rev-list", "--count", f"{start_head}..HEAD") != "1":
        return False
    if _git(repo, "log", "-1", "--format=%B", "HEAD").strip() != message.strip():
        return False
    changed = set(filter(None, _git(repo, "diff", "--name-only", start_head, "HEAD", "--").splitlines()))
    return bool(changed) and all(_covered(path, writes) for path in changed)


class CompletionLedger:
    """Small resumable executor. It refuses ambiguity rather than cleaning up unrelated work."""

    def __init__(self, repo: Path, *, runner: Runner = subprocess_runner, say: Callable[[str], None] = print) -> None:
        self.repo = repo
        self.runner = runner
        self.say = say

    def _prepare(self, step: Step, state: dict[str, Any], *, resume_interrupted: bool) -> bool:
        """Resolve an interrupted step; true only when its exact commit is already present."""
        progress = state.get("in_progress")
        if not progress or progress.get("step") != step.key:
            return False
        start_head = str(progress.get("head"))
        if step.commit_message and _own_commit_completed(self.repo, start_head, step.writes, step.commit_message):
            self.say(f"{step.key}: interrupted after its exact commit; accepting the commit and continuing")
            return True
        changed = _changed(self.repo)
        if not changed:
            state.pop("in_progress", None)
            self.say(f"{step.key}: interrupted before any tracked evidence write; retrying from the current committed tree")
            return False
        if _git(self.repo, "rev-parse", "HEAD") != start_head:
            raise Refusal([f"{step.key} was interrupted at {start_head[:12]}, but HEAD moved with uncommitted writes; inspect the interruption deliberately"])
        unexpected = sorted(path for path in changed if not _covered(path, step.writes))
        if unexpected:
            raise Refusal([f"{step.key} was interrupted with unrelated changes ({', '.join(unexpected[:5])}); not removing them"])
        if not resume_interrupted:
            raise Refusal([f"{step.key} is marked interrupted; rerun with --resume-interrupted to restore only its declared writes and retry"])
        _restore_writes(self.repo, start_head, step.writes)
        state.setdefault("interruption_recoveries", []).append({"step": step.key, "head": start_head, "restored": list(step.writes)})
        self.say(f"{step.key}: restored only declared writes after interruption; retrying")
        return False

    def run(self, *, resume_interrupted: bool = False) -> dict[str, Any]:
        state = load_state(self.repo)
        if _changed(self.repo) and not state.get("in_progress"):
            raise Refusal(["tracked or untracked files have uncommitted changes; the evidence controller starts only from a committed tree"])
        for step in steps():
            row = state.get("steps", {}).get(step.key, {})
            if row.get("done") is True:
                self.say(f"{step.key}: already done; skipped")
                continue
            already_committed = self._prepare(step, state, resume_interrupted=resume_interrupted)
            if already_committed:
                state.setdefault("steps", {})[step.key] = {"done": True, "head": _git(self.repo, "rev-parse", "HEAD"), "completed_utc": utc_now()}
                state.pop("in_progress", None)
                state.pop("last_error", None)
                save_state(self.repo, state)
                self.say(f"{step.key}: done")
                continue
            head = _git(self.repo, "rev-parse", "HEAD")
            state["in_progress"] = {"step": step.key, "head": head, "writes": list(step.writes)}
            save_state(self.repo, state)
            for argv in step.commands:
                done = self.runner(self.repo, argv)
                if done.returncode != 0:
                    detail = (done.stderr or done.stdout).strip()[-600:]
                    state["last_error"] = {"step": step.key, "command": list(argv), "exit": done.returncode, "output": detail}
                    save_state(self.repo, state)
                    raise Refusal([f"{step.key}: `{' '.join(argv)}` exited {done.returncode}: {detail}"])
            if step.commit_message:
                made = _commit_exact(self.repo, step.writes, step.commit_message)
                if made:
                    self.say(f"{step.key}: committed {made[:12]}")
            state.setdefault("steps", {})[step.key] = {"done": True, "head": _git(self.repo, "rev-parse", "HEAD"), "completed_utc": utc_now()}
            state.pop("in_progress", None)
            state.pop("last_error", None)
            save_state(self.repo, state)
            self.say(f"{step.key}: done")
        return state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="offline: pure control of the hard-coded order")
    sub.add_parser("plan", help="offline: print the exact resumable order")
    status = sub.add_parser("status", help="NETWORK, read-only: print and checkpoint the exact run/job observation in gitdir")
    status.add_argument("--no-write", action="store_true", help="do not write the gitdir observation checkpoint")
    sub.add_parser("validation-artifact-outcome", help="NETWORK, read-only: archive the artifact if acceptable, else write exact rule-15 refusal evidence")
    resume = sub.add_parser("resume", help="NETWORK, read-only GitHub plus local evidence commits; refuses while the run is unfinished")
    resume.add_argument("--resume-interrupted", action="store_true", help="restore only an interrupted step's declared writes and retry it")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    try:
        if args.command == "check":
            problems = order_problems()
            if problems:
                for problem in problems:
                    print(f"finalrun-completion-ledger: {problem}", file=sys.stderr)
                return 1
            print("finalrun-completion-ledger: order control passes; terminal evidence order is record -> strict ledger -> archive -> artifact -> offline checks")
            return 0
        if args.command == "plan":
            print(plan_text())
            return 0
        if args.command == "validation-artifact-outcome":
            body = validation_artifact_outcome(root)
            print(f"finalrun-completion-ledger: validation artifact outcome `{body['outcome']}` written to {OUTCOME_JSON}")
            return 0
        observation = fetch_observation()
        if args.command == "status":
            if not args.no_write:
                atomic_write_json(observation_path(root), observation)
            print(json.dumps(observation, indent=2, sort_keys=True))
            classification = classify_observation(observation)
            print(f"finalrun-completion-ledger: {classification}")
            return 0 if classification in {TERMINAL_SUCCESS, TERMINAL_RED} else 2
        refusal = terminal_refusal(observation)
        if refusal:
            atomic_write_json(observation_path(root), observation)
            print(f"finalrun-completion-ledger: REFUSING: {refusal}", file=sys.stderr)
            return 2
        final_state = CompletionLedger(root).run(resume_interrupted=args.resume_interrupted)
        print(f"finalrun-completion-ledger: complete; {len(final_state.get('steps', {}))} checkpointed step(s) are done")
        return 0
    except Refusal as exc:
        for reason in exc.reasons:
            print(f"finalrun-completion-ledger: REFUSING: {reason}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
