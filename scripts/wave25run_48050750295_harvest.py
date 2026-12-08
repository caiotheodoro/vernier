"""Evidence accretion outcome for final wave-25 hosted run 48050750295.

Run ``48050750295`` is the final-head hosted run of the wave-25 integrated head
``b4f11d827b61c192adc3b5fddb030d969a6268ed`` on ``hillclimb/w25-integrated-vernier``.
It completed ``failure`` (validate failure, space failure, history success). This file is the
wave-26 harvest lane's machine-pinned piece of the lawful red-evidence order the wave-24
final-run lane established (``scripts/finalrun_48022881658_completion_ledger.py``):

1. the run is terminal at the exact head — an unfinished run is neither red nor green and no
   mutation would be lawful;
2. the mutable run record was retaken (``make ci-runs-all`` / ``make ci-runs-status``) and
   committed alone;
3. the strict red-ledger tail (``make ci-red-history-observe`` / ``make ci-red-history`` /
   ``make check-ci-red-history STRICT=1``) was taken and committed before archive commits moved
   outside the ledger horizon;
4. the run's hosted validation-log artifact is archived exactly as GitHub serves it, or a
   rule-15 refusal is recorded as negative evidence — never weakened, never read as validation;

``validation-artifact-outcome`` performs step 4 (network, read-only GETs) and writes
``docs/observations/wave25run-48050750295-harvest/validation-artifact-outcome.json``.
``--check`` is the offline fixed point: the committed outcome file is internally consistent
with the terminal observation and the archive manifest. Nothing here triggers, reruns or
cancels a hosted job, and nothing here is validation-green evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
RUN_ID = 48050750295
FINAL_HEAD = "b4f11d827b61c192adc3b5fddb030d969a6268ed"
INTEGRATION_BRANCH = "hillclimb/w25-integrated-vernier"
REPO = "caiotheodoro/vernier"
API = "https://api.github.com"
STATE_SCHEMA = "vernier.wave25run-48050750295-harvest.v1"
OUTCOME_DIR = Path("docs/observations/wave25run-48050750295-harvest")
OUTCOME_JSON = OUTCOME_DIR / "validation-artifact-outcome.json"
TERMINAL_SUCCESS = "terminal-success"
TERMINAL_RED = "terminal-red"
UNFINISHED = "unfinished"
WRONG_HEAD = "wrong-head"
INCONSISTENT = "inconsistent"
COMPLETED_CONCLUSIONS = {"success", "failure", "cancelled", "timed_out", "action_required", "neutral", "skipped", "stale"}


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def trim_job(job: Mapping[str, Any]) -> dict[str, Any]:
    """The job facts needed for a terminal gate; no person or log content is copied."""
    return {
        key: job.get(key)
        for key in ("id", "name", "status", "conclusion", "started_at", "completed_at")
    }


def trim_run(run: Mapping[str, Any], jobs: list[Mapping[str, Any]], *, observed_at: str) -> dict[str, Any]:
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


def _get_json(url: str) -> tuple[int, Any]:
    headers = {"User-Agent": "vernier-wave25run-harvest (read-only)", "Accept": "application/vnd.github+json"}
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
        raise SystemExit(f"GitHub answered {code} for run {RUN_ID}; no observation was written")
    code_jobs, jobs_payload = get(f"{API}/repos/{REPO}/actions/runs/{RUN_ID}/jobs?per_page=100")
    if code_jobs != 200 or not isinstance(jobs_payload, dict) or not isinstance(jobs_payload.get("jobs"), list):
        raise SystemExit(f"GitHub answered {code_jobs} for the jobs of run {RUN_ID}; no observation was written")
    return trim_run(run, jobs_payload["jobs"], observed_at=now())


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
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

    This deliberately does not loosen rule 15. A failed or cancelled validate job can leave a
    syntactically incomplete log; those bytes remain outside the content-addressed archive, while
    their digests, boundary lines and the archive rule's refusal are committed as the negative
    outcome. That rule-15 refusal is not validation success.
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


def check(root: Path) -> list[str]:
    """Offline fixed point: the committed outcome file matches the archive's state exactly."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import evidence_archive as ea  # noqa: PLC0415

    problems: list[str] = []
    path = root / OUTCOME_JSON
    if not path.is_file():
        return [f"{OUTCOME_JSON} is missing; the harvest outcome is not committed"]
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return [f"{OUTCOME_JSON} is not valid JSON"]
    if body.get("schema") != STATE_SCHEMA + ".validation-artifact-outcome":
        problems.append(f"{OUTCOME_JSON}: schema is not {STATE_SCHEMA}.validation-artifact-outcome")
    run = body.get("run") if isinstance(body.get("run"), dict) else {}
    if run.get("id") != RUN_ID or run.get("head_sha") != FINAL_HEAD or run.get("head_branch") != INTEGRATION_BRANCH:
        problems.append(f"{OUTCOME_JSON}: the run block is not exactly run {RUN_ID} on {FINAL_HEAD} of {INTEGRATION_BRANCH}")
    if run.get("status") != "completed" or run.get("conclusion") != "failure":
        problems.append(f"{OUTCOME_JSON}: the run is not recorded as completed/failure; nothing may be read as green")
    outcome = body.get("outcome")
    archive_object = body.get("archive_object")
    if outcome not in {"archived", "already-archived", "refused-rule15"}:
        problems.append(f"{OUTCOME_JSON}: outcome {outcome!r} is not one of archived/already-archived/refused-rule15")
    if outcome == "refused-rule15":
        if not body.get("archive_refusal"):
            problems.append(f"{OUTCOME_JSON}: a rule-15 refusal must quote the archive rule's refusal")
        if archive_object is not None:
            problems.append(f"{OUTCOME_JSON}: a refused artifact must not name an archive object")
    else:
        if not isinstance(archive_object, str) or not archive_object.endswith(".zip"):
            problems.append(f"{OUTCOME_JSON}: an archived outcome must name the .zip object")
        manifest = ea.load_manifest(root)
        entry = next(
            (
                item
                for item in manifest["objects"]
                if item.get("kind") == ea.HOSTED_VALIDATION_LOG and str((item.get("run") or {}).get("id")) == str(RUN_ID)
            ),
            None,
        )
        if entry is None:
            problems.append(f"{OUTCOME_JSON}: outcome is {outcome} but the archive manifest holds no hosted validation-log of run {RUN_ID}")
        elif archive_object and str(entry.get("object")) != archive_object:
            problems.append(f"{OUTCOME_JSON}: the outcome's object is not the manifest's object for run {RUN_ID}")
    served = body.get("served_zip")
    if isinstance(served, dict) and isinstance(served.get("zip_sha256"), str):
        if served.get("zip_sha256") != hashlib.sha256(b"").hexdigest() and len(str(served["zip_sha256"])) != 64:
            problems.append(f"{OUTCOME_JSON}: the served zip digest is not a SHA-256 hex digest")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default=None, choices=["validation-artifact-outcome"])
    parser.add_argument("--check", action="store_true", help="offline fixed point over the committed outcome (the default)")
    args = parser.parse_args(argv)
    root = _ROOT
    if args.command == "validation-artifact-outcome":
        body = validation_artifact_outcome(root)
        print(f"wave25run-harvest: outcome {body['outcome']} for run {RUN_ID}; archive object {body.get('archive_object')}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"check-wave25run-harvest: {problem}")
    if problems:
        return 1
    print(f"check-wave25run-harvest: the committed outcome of run {RUN_ID} is consistent; it is red evidence, not validation")
    return 0


if __name__ == "__main__":
    sys.exit(main())
