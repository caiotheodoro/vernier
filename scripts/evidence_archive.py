"""A tracked, content-addressed archive for evidence written outside the tree (`docs/DECISIONS.md` D151).

An integration report and an independent verifier's report are written beside the repository,
about one commit of it. Until D151 neither could be committed: at the repository root the
fifth integration report failed `make check-release-metadata`, because it names the two dated
snapshots and is neither held to them nor exempted (`scripts/snapshot_claims.py`, rule C), and
the integrator rightly would not exempt a file by hand. So the record of what was merged, what
was refused and what the verifier found lived on one machine, and the runs it cites were in no
committed file.

The conflict is between two kinds of document. A current-state document says what is true now
and is held to the tree. A report says what its author saw at one commit; it is false as a
description of any later tree, and editing it to keep up would destroy it as a record. This
archive holds the second kind so that it cannot be mistaken for the first:

    docs/archive/objects/<sha256><suffix>   the bytes, named by their own digest
    docs/archive/MANIFEST.json              what each object is, and which commit it is about
    docs/archive/README.md                  rendered from the manifest and the objects; nothing typed

    python3 scripts/evidence_archive.py add --file <path> --role <role> --wave <n> \
        --describes-branch <branch> --describes-commit <sha>
    python3 scripts/evidence_archive.py observe-run <run id> [--log-lines <regex>] [--for <object>]
    python3 scripts/evidence_archive.py --render
    python3 scripts/evidence_archive.py --check      # make check-evidence-archive, in make validate

`add` copies a file byte for byte; it does not read GitHub. `observe-run` is the only command
that uses the network: read-only GETs to api.github.com for one run of the validation workflow
(the run, its jobs and steps, its artifacts' names and digests, and on request the lines of a
failed job's log that match a pattern, with the digest of the whole log as served). What the
API answered is stored as an object like any other. A token in `GITHUB_TOKEN`, if set, is sent
only to api.github.com and is never written; a job's log needs one.

`--check` is offline and exact:

1. **An object is its digest.** Every file under `docs/archive/objects/` is named by the
   SHA-256 of its bytes and is in the manifest with that digest and size; every manifest entry
   has its file; nothing else is in `docs/archive/`. An edited object fails under its own name.
2. **A report is about a commit this history has.** `describes.commit` is a full commit id
   that exists, the report's text names it (by a prefix of seven or more characters), the
   archive was written at a commit that descends from it, and HEAD descends from both. In a
   checkout without history, or a shallow one, the ancestry checks cannot run and say so.
3. **Every run a report names is backed by an observation in the archive.** Each run id in a
   report's text has a run observation here. `docs/CI-RUNS.json` is not accepted in its place:
   it keeps the newest few runs of a branch and drops the rest at the next retake. A run that
   is in both must have the same commit and conclusion in both.
4. **A run observation is of a finished run**, names the full commit it ran on, and is filed
   under the report that names it. An observation of a run still in progress is refused: it
   would be the false snapshot this archive exists to avoid. A run on a commit this clone does
   not have (the head of a branch that was not merged) is printed, not refused.
5. **The index is the rendering.** `docs/archive/README.md` equals `render()` of the manifest
   and the objects.
6. **A citation resolves.** Any tracked text file that names `docs/archive/objects/<name>`
   names an object that exists.

What it does not hold. That a report is right: it is evidence of what was reported, and the
index says which later observation settles each thing a report left open. That GitHub still
has the runs: an observation is dated. That a log excerpt is the whole log: it is the lines
that matched, and the digest lets anyone who can still download the log check them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent

ARCHIVE = "docs/archive"
OBJECTS = f"{ARCHIVE}/objects"
MANIFEST = f"{ARCHIVE}/MANIFEST.json"
INDEX = f"{ARCHIVE}/README.md"
CI_RUNS = "docs/CI-RUNS.json"
SCHEMA = "vernier.evidence_archive.v1"
RUN_SCHEMA = "vernier.evidence_archive.ci_run.v1"
ROLES = ("integration-report", "independent-verifier-report")
REPORT = "report"
RUN = "ci-run-observation"
REPO = "caiotheodoro/vernier"
API = "https://api.github.com"
_UA = "vernier-evidence-archive (read-only)"

_HEX64 = re.compile(r"[0-9a-f]{64}")
_FULL_COMMIT = re.compile(r"[0-9a-f]{40}")
# A workflow run id as GitHub writes it today: eleven digits, not part of a longer number.
_RUN_ID = re.compile(r"(?<![\d.])\d{11}(?![\d.])")
_CITATION = re.compile(re.escape(OBJECTS) + r"/([0-9A-Za-z._-]+)")
_TEXT_SUFFIXES = (".md", ".txt", ".cff", ".tex", ".py", ".json", ".yml", ".toml")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)


def history_available(root: Path) -> str | None:
    """None if commits can be looked up here, else why not."""
    inside = _git(root, "rev-parse", "--show-toplevel")
    if inside.returncode != 0 or Path(inside.stdout.decode().strip()).resolve() != root.resolve():
        return "this checkout has no git history of its own"
    if _git(root, "rev-parse", "--is-shallow-repository").stdout.decode().strip() == "true":
        return "this clone is shallow"
    return None


def _is_commit(root: Path, commit: str) -> bool:
    return _git(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def _is_ancestor(root: Path, older: str, newer: str) -> bool:
    return _git(root, "merge-base", "--is-ancestor", older, newer).returncode == 0


def load_manifest(root: Path) -> dict[str, Any]:
    path = root / MANIFEST
    if not path.is_file():
        return {"schema": SCHEMA, "objects": []}
    manifest: dict[str, Any] = json.loads(path.read_text())
    return manifest


def _dump(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _write_manifest(root: Path, manifest: dict[str, Any]) -> None:
    manifest["objects"] = sorted(manifest["objects"], key=lambda e: (e["kind"], str(e.get("wave", "")), e["title"], e["sha256"]))
    (root / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
    (root / MANIFEST).write_text(_dump(manifest))
    (root / INDEX).write_text(render(root, manifest))


def _store(root: Path, data: bytes, suffix: str) -> str:
    rel = f"{OBJECTS}/{sha256(data)}{suffix}"
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)
    return rel


def _run_ids(text: str) -> list[str]:
    return sorted(set(_RUN_ID.findall(text)))


def _ci_runs(root: Path) -> dict[str, dict[str, Any]]:
    """run id -> {head_sha, conclusion}, from every place docs/CI-RUNS.json lists a run."""
    path = root / CI_RUNS
    if not path.is_file():
        return {}
    snapshot = json.loads(path.read_text())
    runs: dict[str, dict[str, Any]] = {}
    for record in snapshot.get("branches", {}).values():
        for run in record.get("runs") or []:
            runs[str(run["id"])] = {"head_sha": run.get("head_sha"), "conclusion": run.get("conclusion")}
    for head in snapshot.get("remote_heads", {}).get("heads", []):
        for run in head.get("runs_for_head") or []:
            runs.setdefault(str(run["id"]), {"head_sha": head.get("head_sha"), "conclusion": run.get("conclusion")})
    return runs


def _observations(root: Path, manifest: dict[str, Any]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """run id -> (manifest entry, the stored observation), for every readable run observation."""
    found: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for entry in manifest["objects"]:
        path = root / entry["object"]
        if entry["kind"] == RUN and path.is_file():
            body = json.loads(path.read_text())
            found[str(body.get("run", {}).get("id"))] = (entry, body)
    return found


# --- add -------------------------------------------------------------------------------------


def add_report(root: Path, source: Path, *, role: str, wave: int, branch: str, commit: str, title: str | None, now: str | None = None) -> str:
    if role not in ROLES:
        raise SystemExit(f"evidence-archive: --role is one of {', '.join(ROLES)}")
    if not _FULL_COMMIT.fullmatch(commit):
        raise SystemExit("evidence-archive: --describes-commit takes the full 40-character commit id")
    why_not = history_available(root)
    if why_not:
        raise SystemExit(f"evidence-archive: cannot archive here: {why_not}")
    if not _is_commit(root, commit):
        raise SystemExit(f"evidence-archive: {commit} is not a commit in this clone")
    head = _git(root, "rev-parse", "HEAD").stdout.decode().strip()
    if not _is_ancestor(root, commit, head):
        raise SystemExit(f"evidence-archive: HEAD does not descend from {commit[:12]}: the report is about another line of history")
    data = source.read_bytes()
    text = data.decode("utf-8")  # a report is text; anything else is refused here
    if commit[:7] not in text:
        raise SystemExit(f"evidence-archive: the file does not name {commit[:7]}: it does not say it is about that commit")
    rel = _store(root, data, source.suffix or ".md")
    manifest = load_manifest(root)
    if any(e["sha256"] == sha256(data) for e in manifest["objects"]):
        raise SystemExit(f"evidence-archive: these bytes are already archived as {rel}")
    manifest["objects"].append(
        {
            "object": rel,
            "sha256": sha256(data),
            "bytes": len(data),
            "kind": REPORT,
            "role": role,
            "wave": wave,
            "title": title or f"wave {wave} {role.replace('-', ' ')}",
            "describes": {"branch": branch, "commit": commit},
            "source": {
                "file_name": source.name,
                "written": "outside the repository, about the commit named; not generated from the tree and held to nothing in it",
            },
            "archived": {"at_commit": head, "utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
        }
    )
    _write_manifest(root, manifest)
    return rel


# --- observe-run (network, read-only) --------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _get(url: str, *, raw: bool = False) -> tuple[int, Any]:
    """One GET. A redirect (a job's log is served from another host) is followed once, without the token."""
    headers = {"User-Agent": _UA, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith(API + "/"):
        headers["Authorization"] = f"Bearer {token}"
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=120) as response:
            body = response.read()
            return response.status, body if raw else json.loads(body)
    except urllib.error.HTTPError as exc:
        location = exc.headers.get("Location") if exc.code in (301, 302, 303, 307, 308) else None
        if location and url.startswith(API + "/"):
            try:
                with opener.open(urllib.request.Request(location, headers={"User-Agent": _UA}), timeout=120) as response:
                    body = response.read()
                    return response.status, body if raw else json.loads(body)
            except urllib.error.HTTPError as inner:
                return inner.code, None
        return exc.code, None


def trim_run(run: dict[str, Any], jobs: list[dict[str, Any]], artifacts: list[dict[str, Any]]) -> dict[str, Any]:
    """What is kept of the API's answers: what ran, on which commit, and how it ended. No person's name."""
    return {
        "run": {
            key: run.get(key)
            for key in ("id", "html_url", "event", "head_branch", "head_sha", "status", "conclusion", "run_attempt", "run_number", "created_at", "updated_at", "path")
        },
        "jobs": [
            {
                "id": job.get("id"),
                "name": job.get("name"),
                "status": job.get("status"),
                "conclusion": job.get("conclusion"),
                "started_at": job.get("started_at"),
                "completed_at": job.get("completed_at"),
                "steps": [{"name": step.get("name"), "conclusion": step.get("conclusion")} for step in job.get("steps") or []],
            }
            for job in sorted(jobs, key=lambda j: str(j.get("name")))
        ],
        "artifacts": [
            {key: artifact.get(key) for key in ("id", "name", "size_in_bytes", "digest", "expired", "created_at", "expires_at")}
            for artifact in sorted(artifacts, key=lambda a: str(a.get("name")))
        ],
    }


def excerpt(log: bytes, pattern: str) -> dict[str, Any]:
    """The lines of a job log that match, verbatim, with the digest of the whole log as served."""
    regex = re.compile(pattern)
    lines = log.decode("utf-8", errors="replace").splitlines()
    return {
        "pattern": pattern,
        "log_sha256": sha256(log),
        "log_bytes": len(log),
        "log_lines": len(lines),
        "matched": [{"line": number, "text": line} for number, line in enumerate(lines, start=1) if regex.search(line)],
    }


def observe_run(root: Path, run_id: int, *, log_lines: str | None, for_object: str | None) -> str:
    code, run = _get(f"{API}/repos/{REPO}/actions/runs/{run_id}")
    if code != 200 or not isinstance(run, dict):
        raise SystemExit(f"evidence-archive: GitHub answered {code} for run {run_id}; nothing written")
    if run.get("status") != "completed":
        raise SystemExit(f"evidence-archive: run {run_id} is {run.get('status')}, not completed; an observation of it would be stale when it ends. Nothing written")
    code_jobs, jobs = _get(f"{API}/repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100")
    code_artifacts, artifacts = _get(f"{API}/repos/{REPO}/actions/runs/{run_id}/artifacts?per_page=100")
    if code_jobs != 200 or code_artifacts != 200:
        raise SystemExit(f"evidence-archive: GitHub answered {code_jobs} for the jobs and {code_artifacts} for the artifacts of run {run_id}; nothing written")
    body = trim_run(run, jobs.get("jobs") or [], artifacts.get("artifacts") or [])
    body = {"schema": RUN_SCHEMA, "repository": REPO, "retrieved_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), **body, "log_excerpts": []}
    if log_lines:
        for job in body["jobs"]:
            if job["conclusion"] != "failure":
                continue
            code_log, log = _get(f"{API}/repos/{REPO}/actions/jobs/{job['id']}/logs", raw=True)
            if code_log != 200 or not isinstance(log, bytes):
                raise SystemExit(f"evidence-archive: GitHub answered {code_log} for the log of job {job['id']} (a log needs GITHUB_TOKEN); nothing written")
            body["log_excerpts"].append({"job": job["name"], "job_id": job["id"], **excerpt(log, log_lines)})
    return file_observation(root, body, for_object=for_object)


def file_observation(root: Path, body: dict[str, Any], *, for_object: str | None) -> str:
    """Store one run observation and list it in the manifest, under the report that names the run."""
    manifest = load_manifest(root)
    run_id = str(body["run"]["id"])
    reports = [e for e in manifest["objects"] if e["kind"] == REPORT and run_id in _run_ids((root / e["object"]).read_text())]
    if for_object:
        reports = [e for e in reports if e["object"] == for_object or e["sha256"].startswith(for_object)]
    if not reports:
        raise SystemExit(f"evidence-archive: no archived report names run {run_id}; an observation is filed under the report it backs")
    if run_id in _observations(root, manifest):
        raise SystemExit(f"evidence-archive: run {run_id} already has an observation in the archive; a second one would be a second answer")
    data = _dump(body).encode()
    rel = _store(root, data, ".json")
    manifest["objects"].append(
        {
            "object": rel,
            "sha256": sha256(data),
            "bytes": len(data),
            "kind": RUN,
            "title": f"run {run_id}",
            "backs": sorted(e["object"] for e in reports),
            "source": {"api": f"{API}/repos/{REPO}/actions/runs/{run_id}", "retrieved_utc": body["retrieved_utc"]},
        }
    )
    _write_manifest(root, manifest)
    return rel


# --- render ----------------------------------------------------------------------------------


def _short(rel: str) -> str:
    name = rel.rsplit("/", 1)[-1]
    return f"[`{name[:12]}`](objects/{name})"


def _failed(body: dict[str, Any]) -> str:
    failed = [f"{job['name']}: {step['name']}" for job in body["jobs"] for step in job["steps"] if step["conclusion"] == "failure"]
    return "; ".join(failed) if failed else "none"


def render(root: Path, manifest: dict[str, Any]) -> str:
    observations = _observations(root, manifest)
    reports = [e for e in manifest["objects"] if e["kind"] == REPORT]
    lines = [
        "# Evidence archive",
        "",
        "Generated by `scripts/evidence_archive.py` from `docs/archive/MANIFEST.json` and the objects it",
        "lists; nothing here is typed, and `make check-evidence-archive` (in `make validate`) fails if this",
        "page is not that rendering (`docs/DECISIONS.md` D151).",
        "",
        "**None of these files describes the tree it sits in.** Each report was written outside the",
        "repository about the one commit named beside it, and is kept byte for byte under the SHA-256 of",
        "its bytes. It is evidence of what was reported at that commit. Where a report says a run had not",
        "finished, the run table below gives how it ended; the report itself is not edited. For what is",
        "true now, read `docs/HANDOFF.md`.",
        "",
        "## Reports",
        "",
        "| Wave | Role | About branch | About commit | Object | Bytes | Archived at commit |",
        "|---|---|---|---|---|---|---|",
    ]
    for entry in reports:
        lines.append(
            f"| {entry['wave']} | {entry['role'].replace('-', ' ')} | `{entry['describes']['branch']}` | `{entry['describes']['commit']}` "
            f"| {_short(entry['object'])} | {entry['bytes']} | `{entry['archived']['at_commit'][:12]}` |"
        )
    named_by: dict[str, list[str]] = {}
    lines += ["", "## What each report is, and the runs it names", ""]
    for entry in reports:
        path = root / entry["object"]
        named = _run_ids(path.read_text()) if path.is_file() else []
        for run_id in named:
            named_by.setdefault(run_id, []).append(entry["sha256"][:12])
        missing = [run_id for run_id in named if run_id not in observations]
        lines.append(
            f"- **{entry['title']}**, {_short(entry['object'])}: SHA-256 `{entry['sha256']}`, source file name `{entry['source']['file_name']}`, "
            f"written {entry['source']['written']}. It names {len(named)} workflow run(s); {len(named) - len(missing)} have an observation below"
            + (f"; **none is held for {', '.join(missing)}**." if missing else ".")
        )
    lines += [
        "",
        "## Runs, as GitHub reported them once finished",
        "",
        "One object per run: the run, its jobs and steps, and its artifacts' names and digests, as the API",
        "answered at the time shown. A run a report calls unfinished or does not conclude on is concluded here.",
        "",
        "| Run | Branch | Commit | Conclusion | Failed steps | Observation | Observed (UTC) | Named by |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for run_id, (obs_entry, body) in sorted(observations.items()):
        run = body["run"]
        lines.append(
            f"| {run_id} | `{run['head_branch']}` | `{str(run['head_sha'])[:12]}` | {run['status']} / {run['conclusion']} | {_failed(body)} "
            f"| {_short(obs_entry['object'])} | {body['retrieved_utc']} | {', '.join(f'`{d}`' for d in named_by.get(run_id, []))} |"
        )
    excerpts = [(run_id, body, block) for run_id, (_, body) in sorted(observations.items()) for block in body.get("log_excerpts") or []]
    if excerpts:
        lines += ["", "## Log lines kept", ""]
        for run_id, body, block in excerpts:
            lines += [
                f"Run {run_id} on `{str(body['run']['head_sha'])[:12]}`, job `{block['job']}`: the {len(block['matched'])} line(s) matching",
                f"`{block['pattern']}` of a log of {block['log_lines']} lines and {block['log_bytes']} bytes (SHA-256 `{block['log_sha256']}`,",
                f"as served {body['retrieved_utc']}).",
                "",
                "```",
                *[f"{match['line']}: {match['text']}" for match in block["matched"]],
                "```",
                "",
            ]
        lines.pop()
    artifacts = [(run_id, body, a) for run_id, (_, body) in sorted(observations.items()) for a in body.get("artifacts") or []]
    if artifacts:
        lines += [
            "",
            "## Artifacts the observed runs uploaded",
            "",
            "Names and digests as GitHub listed them. The files are not copied here: a run's reports, when",
            "committed, are under `docs/observations/ci-runs/` and held by `make check-ci-observations`.",
            "",
            "| Run | Artifact | Bytes | Digest | Expires |",
            "|---|---|---|---|---|",
        ]
        for run_id, _, artifact in artifacts:
            lines.append(f"| {run_id} | `{artifact['name']}` | {artifact['size_in_bytes']} | `{artifact['digest']}` | {artifact['expires_at']} |")
    return "\n".join(lines) + "\n"


# --- check -----------------------------------------------------------------------------------


def object_name_errors(root: Path) -> list[str]:
    """Rule 1's first half, usable alone: a file under the objects directory is named by its digest."""
    directory = root / OBJECTS
    errors = []
    for path in sorted(directory.iterdir()) if directory.is_dir() else []:
        rel = path.relative_to(root).as_posix()
        if not path.is_file():
            errors.append(f"{rel} is not a file")
        elif path.name.split(".", 1)[0] != sha256(path.read_bytes()):
            errors.append(f"{rel} is not named by the SHA-256 of its bytes: an archived object is never edited; archive the new bytes as a new object")
    return errors


def is_object(root: Path, rel: str) -> bool:
    """True if `rel` is a file under the objects directory named by the digest of its own bytes."""
    path = root / rel
    return rel.startswith(OBJECTS + "/") and path.is_file() and path.name.split(".", 1)[0] == sha256(path.read_bytes())


def _tracked(root: Path) -> list[str]:
    listed = _git(root, "ls-files", "-z")
    if listed.returncode == 0 and history_available(root) is None:
        return [p for p in listed.stdout.decode().split("\0") if p]
    return [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def citation_errors(root: Path) -> list[str]:
    """Rule 6."""
    errors = []
    for rel in sorted(_tracked(root)):
        path = root / rel
        if rel.startswith(ARCHIVE + "/") or path.suffix not in _TEXT_SUFFIXES or not path.is_file():
            continue
        for name in sorted(set(_CITATION.findall(path.read_text(errors="replace")))):
            if _HEX64.match(name) and not (root / OBJECTS / name).is_file():
                errors.append(f"{rel} cites {OBJECTS}/{name}, which is not in the archive")
    return errors


def check(root: Path) -> tuple[list[str], list[str]]:
    """(findings, lines to print)."""
    notes: list[str] = []
    manifest_path = root / MANIFEST
    if not manifest_path.is_file():
        return [f"{MANIFEST} is missing"], notes
    manifest = load_manifest(root)
    findings = object_name_errors(root)
    if manifest.get("schema") != SCHEMA:
        findings.append(f"{MANIFEST} has schema {manifest.get('schema')!r}, not {SCHEMA!r}")
    entries: list[dict[str, Any]] = manifest.get("objects") or []

    # 1. objects and manifest are the same set, with the digests and sizes recorded.
    listed = {e["object"] for e in entries}
    present = {p.relative_to(root).as_posix() for p in (root / OBJECTS).iterdir()} if (root / OBJECTS).is_dir() else set()
    findings += [f"{rel} is in {OBJECTS}/ and not in the manifest: nothing says what it is" for rel in sorted(present - listed)]
    findings += [f"{rel} is in the manifest and not in {OBJECTS}/" for rel in sorted(listed - present)]
    if len(listed) != len(entries):
        findings.append("the manifest lists an object twice")
    stray = sorted(
        p.relative_to(root).as_posix()
        for p in (root / ARCHIVE).rglob("*")
        if p.is_file() and p.relative_to(root).as_posix() not in {MANIFEST, INDEX} and not p.relative_to(root).as_posix().startswith(OBJECTS + "/")
    )
    findings += [f"{rel} is in {ARCHIVE}/ and is neither the manifest, the index nor an object" for rel in stray]
    for entry in entries:
        path = root / entry["object"]
        if not path.is_file():
            continue
        data = path.read_bytes()
        if entry.get("sha256") != sha256(data) or entry.get("bytes") != len(data) or not entry["object"].startswith(f"{OBJECTS}/{entry.get('sha256')}"):
            findings.append(f"{entry['object']}: the manifest's digest, size or path is not the file's")
        if entry.get("kind") not in (REPORT, RUN):
            findings.append(f"{entry['object']}: kind {entry.get('kind')!r} is not one this archive holds")

    why_not = history_available(root)
    head = None if why_not else _git(root, "rev-parse", "HEAD").stdout.decode().strip()
    if why_not:
        notes.append(f"commits NOT checked against history: {why_not}")
    ci_runs = _ci_runs(root)
    observations = _observations(root, manifest)
    reports = [e for e in entries if e.get("kind") == REPORT and (root / e["object"]).is_file()]

    # 2. a report is about a commit this history has.
    for entry in reports:
        rel = entry["object"]
        text = (root / rel).read_text()
        commit = str(entry.get("describes", {}).get("commit"))
        at = str(entry.get("archived", {}).get("at_commit"))
        if entry.get("role") not in ROLES:
            findings.append(f"{rel}: role {entry.get('role')!r} is not one of {', '.join(ROLES)}")
        if not _FULL_COMMIT.fullmatch(commit) or not _FULL_COMMIT.fullmatch(at):
            findings.append(f"{rel}: the manifest does not give the commit it is about and the commit it was archived at as full ids")
            continue
        if commit[:7] not in text:
            findings.append(f"{rel}: the manifest says it is about {commit[:12]}, and its text does not name that commit")
        if head is not None:
            for name, value in (("the commit it is about", commit), ("the commit it was archived at", at)):
                if not _is_commit(root, value):
                    findings.append(f"{rel}: {name}, {value[:12]}, is not in this clone")
                elif not _is_ancestor(root, value, head):
                    findings.append(f"{rel}: HEAD does not descend from {name}, {value[:12]}")
            if _is_commit(root, commit) and _is_commit(root, at) and not _is_ancestor(root, commit, at):
                findings.append(f"{rel}: archived at {at[:12]}, which does not descend from the commit it is about, {commit[:12]}")
        # 3. every run it names has a committed observation.
        named = _run_ids(text)
        unbacked = [run_id for run_id in named if run_id not in observations]
        if unbacked:
            findings.append(
                f"{rel} names run(s) {', '.join(unbacked)} and the archive holds no observation of them: "
                f"`python3 scripts/evidence_archive.py observe-run <id>`"
            )
        notes.append(f"{entry.get('title')} ({rel.rsplit('/', 1)[-1][:12]}) about {commit[:12]}: {len(named)} run(s) named, {len(named) - len(unbacked)} with an observation in the archive")

    # 4. a run observation is of a finished run on a commit this history has, filed under a report that names it.
    report_runs = {e["object"]: set(_run_ids((root / e["object"]).read_text())) for e in reports}
    seen: set[str] = set()
    absent: list[str] = []
    for entry in entries:
        if entry.get("kind") != RUN or not (root / entry["object"]).is_file():
            continue
        rel = entry["object"]
        body = json.loads((root / rel).read_text())
        run = body.get("run", {})
        run_id = str(run.get("id"))
        if body.get("schema") != RUN_SCHEMA or body.get("repository") != REPO:
            findings.append(f"{rel}: not a {RUN_SCHEMA} record of {REPO}")
        if run_id in seen:
            findings.append(f"{rel}: a second observation of run {run_id}")
        seen.add(run_id)
        if run.get("status") != "completed" or not run.get("conclusion"):
            findings.append(f"{rel}: run {run_id} was {run.get('status')} when observed; an observation of an unfinished run is not archived")
        if not _FULL_COMMIT.fullmatch(str(run.get("head_sha"))):
            findings.append(f"{rel}: run {run_id} names no full commit")
        elif head is not None and not _is_commit(root, str(run["head_sha"])):
            # Not a finding: a run on the head of a branch that was never merged is on a commit
            # a clone of one branch does not have, and the owner may delete such a branch.
            absent.append(run_id)
        if entry.get("source", {}).get("retrieved_utc") != body.get("retrieved_utc"):
            findings.append(f"{rel}: the manifest's retrieval time is not the observation's")
        backs = entry.get("backs") or []
        if not backs or any(run_id not in report_runs.get(report, set()) for report in backs):
            findings.append(f"{rel}: run {run_id} is not named by the report(s) the manifest files it under")
        listed_run = ci_runs.get(run_id)
        if listed_run is not None and (listed_run["head_sha"] != run.get("head_sha") or listed_run["conclusion"] != run.get("conclusion")):
            findings.append(
                f"{rel}: run {run_id} is {run.get('conclusion')} on {str(run.get('head_sha'))[:12]} here and "
                f"{listed_run['conclusion']} on {str(listed_run['head_sha'])[:12]} in {CI_RUNS}"
            )
        for block in body.get("log_excerpts") or []:
            if not _HEX64.fullmatch(str(block.get("log_sha256"))) or any(not re.search(block["pattern"], m["text"]) for m in block.get("matched") or []):
                findings.append(f"{rel}: a kept log line does not match the pattern it was kept for, or the log has no digest")

    if absent:
        notes.append(f"run(s) {', '.join(sorted(absent))} ran on commits this clone does not have (branches not fetched, or not merged and since deleted)")

    # 5. the index is the rendering.
    index = root / INDEX
    if not index.is_file() or index.read_text() != render(root, manifest):
        findings.append(f"{INDEX} is not the rendering of the manifest and the objects: `python3 scripts/evidence_archive.py --render`")
    # 6. citations resolve.
    findings += citation_errors(root)
    notes.append(f"{len(entries)} object(s): {len(reports)} report(s), {len(observations)} run observation(s)")
    return findings, notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    parser.add_argument("--check", action="store_true", help="offline: hold the archive to its digests, its commits and the run record")
    parser.add_argument("--render", action="store_true", help="offline: rewrite the index from the manifest and the objects")
    commands = parser.add_subparsers(dest="command")
    add = commands.add_parser("add", help="offline: archive one report byte for byte")
    add.add_argument("--file", type=Path, required=True)
    add.add_argument("--role", required=True, choices=ROLES)
    add.add_argument("--wave", type=int, required=True)
    add.add_argument("--describes-branch", required=True)
    add.add_argument("--describes-commit", required=True)
    add.add_argument("--title")
    observe = commands.add_parser("observe-run", help="NETWORK, read-only: archive what GitHub says of one finished run")
    observe.add_argument("run_id", type=int)
    observe.add_argument("--log-lines", help="regex; keep the matching lines of each failed job's log (needs GITHUB_TOKEN)")
    observe.add_argument("--for", dest="for_object", help="file it under this report only (object path or digest prefix)")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.command == "add":
        rel = add_report(root, args.file, role=args.role, wave=args.wave, branch=args.describes_branch, commit=args.describes_commit, title=args.title)
        print(f"evidence-archive: archived {args.file.name} as {rel}")
        return 0
    if args.command == "observe-run":
        rel = observe_run(root, args.run_id, log_lines=args.log_lines, for_object=args.for_object)
        print(f"evidence-archive: run {args.run_id} observed and archived as {rel}")
        return 0
    if args.render:
        (root / INDEX).write_text(render(root, load_manifest(root)))
        print(f"evidence-archive: wrote {INDEX}")
        return 0
    if args.check:
        findings, notes = check(root)
        for note in notes:
            print(f"check-evidence-archive: {note}")
        if findings:
            for finding in findings:
                print(f"check-evidence-archive: {finding}", file=sys.stderr)
            print(f"check-evidence-archive: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
            return 1
        print(f"check-evidence-archive: every object under {OBJECTS}/ is its digest, is about a commit of this history, and has its runs on record.")
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
