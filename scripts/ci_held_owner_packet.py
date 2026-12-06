"""What the owner's decision on a held CI run rests on, and what each disposition does, as a record a program checks.

Run 46605091535's DINOv2 reports are committed and held (`docs/DECISIONS.md` D164): D141's rule
refuses them beside the admitted ones and asks for a dated entry that is the owner's.
`scripts/dinov2_owner_decision.py` (D173) already holds the question of *which comparison between
machines the rule makes*. This module holds the other half, which nothing in the tree stated:

- **Is the held evidence whole?** For every held run: the files beside `held.json` are the ones
  it records; `docs/CI-RUNS.json` lists the run on the commit its provenance record names;
  `docs/archive/` holds GitHub's answer for the run, finished, on that commit; and an **artifact
  receipt** says that the `ci-provenance` artifact GitHub served, on the day it was fetched, has
  the digest the archived observation gives and holds, file for file, the bytes committed here.
  D164 committed the reports from two unmerged branches and downloaded nothing; until the
  receipt, no file on this line said the held bytes were GitHub's.
- **What does each disposition do?** Three, each applied to a scratch copy and read by the
  unchanged gate (`scripts/check_ci_observations.py`): `retain` (nothing moves), `release` (the
  held run is filed beside the admitted ones, which is the step D164 leaves to the owner; the
  verdict of every comparison on record is `scripts/dinov2_owner_decision.py`'s rehearsal, not
  a second one), and `withdraw` (the held reports leave the tree). For each: the gate's
  findings, its exit code, its last line, and what the feature and confidence tolerances then
  rest on, as the gate prints it.
- **Until when can the bytes be fetched again?** The artifact's expiry, as GitHub gave it.

It decides nothing, recommends nothing, changes no rule, moves no report, and writes no entry.

    python3 scripts/ci_held_owner_packet.py --write      # offline: the record and its rendering
    python3 scripts/ci_held_owner_packet.py --check      # offline: both are what is computed now, the evidence is whole
    python3 scripts/ci_held_owner_packet.py --status     # offline: the facts below that move, printed and not stored
    python3 scripts/ci_held_owner_packet.py --observe-artifacts   # NETWORK, read-only GETs: write the receipt

**Stored and not stored.** The record holds what changes only when the held evidence, the rule
or the receipt changes. Three things move with every integration and are computed by `--status`
and `--check`, and written in no file, so that closing a wave does not make this record stale:
how many newer runs of its branch `docs/CI-RUNS.json` can list before it drops the held run (the
gate's rule 1 fails on a held run the record no longer lists); which archived reports name the
run; and how far `docs/archive/` is behind the newest integration this tree is of. The last is
at most one wave by the archive's rule 11 and is one at every closed head, because a wave's
verifier report is written after its integration closes; the command that removes it is
printed.

`--observe-artifacts` is the only command that uses the network: GETs to api.github.com for
each held run's artifact and its zip. A token in `GITHUB_TOKEN` is sent only to api.github.com
and is never written (`scripts/evidence_archive.py::_get`). It writes the receipt or nothing.

`--rehearse-in-history` (offline, slow) answers two limits D204 stated of the dispositions: they
ran on copies without git history, and their lists of files that change were typed here. It
clones the commit checked out, once per disposition, applies the step with `git mv` / `git rm`,
and stores in `history-rehearsal.json` what git then reports changed and what each of four
committed gates exits with in that clone: after the step, after the two generated records are
rewritten there, and after the post-decision completion step that removes this packet when
nothing is held. It is taken at a commit, like the receipt, and `--check` does not retake it:
it refuses it once the held or admitted reports, the tolerance source, or one of the gate
programs whose outcome it records is no longer the bytes it was taken on. Version 3 fingerprints
those report files and gate programs separately, so the refusal names the added, removed or
changed dependency rather than only showing one opaque aggregate digest. A retake moves the
byte bindings the owner-decision dossier keeps of this packet; `--status` and `--check` print
that consequence and the rollback rule (a new restoring commit, never rewritten evidence). It
does not edit `tests/test_dinov2_tolerances.py` in the clone and runs no test there; which pins
move stays a typed line. It chooses nothing.

    python3 scripts/ci_held_owner_packet.py --rehearse-in-history   # offline, minutes: write the rehearsal

What it does not show. That the runner measured correctly: the receipt compares bytes. That the
artifact will be there tomorrow: a receipt is dated. That a disposition is right: the record
says what the gate does after each, and the reason for one is the owner's to write.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_ci_observations as gate  # noqa: E402
import dinov2_observations as obs  # noqa: E402
import dinov2_owner_decision as pkg  # noqa: E402
import evidence_archive as ea  # noqa: E402

PACKET_DIR = f"{obs.OBSERVATIONS_DIR}/held-run-owner-packet"
RECORD = f"{PACKET_DIR}/packet.json"
RECEIPT = f"{PACKET_DIR}/artifact-receipt.json"
REHEARSAL = f"{PACKET_DIR}/history-rehearsal.json"
REHEARSAL_SCHEMA = "vernier.ci-held-run-history-rehearsal.v3"
REHEARSED_BY = "python3 scripts/ci_held_owner_packet.py --rehearse-in-history"
# A rehearsal is stale when any program whose outcome it records changes, not only when the
# reports do. These are the gate scripts run in the clones and the rule source they import/read;
# `obs.TOLERANCE_SOURCE` is also the tolerance source hashed with the reports below.
REHEARSAL_INPUT_FILES = (
    "scripts/ci_held_owner_packet.py",
    "scripts/dinov2_owner_decision.py",
    "scripts/check_ci_observations.py",
    "scripts/dinov2_observations.py",
    "scripts/evidence_archive.py",
    obs.TOLERANCE_SOURCE,
)
# The committed gates run in each clone, by the command line `make` gives them.
REHEARSAL_GATES = (
    ("scripts/check_ci_observations.py",),
    ("scripts/dinov2_owner_decision.py", "--check"),
    ("scripts/ci_held_owner_packet.py", "--check"),
    ("scripts/evidence_archive.py", "--check"),
)
REHEARSAL_REWRITES = (("scripts/dinov2_owner_decision.py", "--write"), ("scripts/ci_held_owner_packet.py", "--write"))
RENDERING = "docs/CI-HELD-RUN-OWNER-PACKET.md"
SCHEMA = "vernier.ci-held-run-owner-packet.v1"
RECEIPT_SCHEMA = "vernier.ci-held-run-artifact-receipt.v1"
GENERATED_BY = "python3 scripts/ci_held_owner_packet.py --write"
OBSERVED_BY = "python3 scripts/ci_held_owner_packet.py --observe-artifacts"
ARTIFACT_PREFIX = "ci-provenance-"
DISPOSITIONS = ("retain", "release", "withdraw")
NOT_DECIDED = "NOT DECIDED"
# Rule 11 of the archive allows a lag of one wave and no more.
MAX_ARCHIVE_LAG = 1


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(value: Any) -> str:
    return json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _load(path: Path) -> Any:
    return json.loads(path.read_text()) if path.is_file() else None


def _observation(root: Path, run: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(manifest entry, body) of the archive's observation of one run, if it holds one."""
    if not (root / ea.MANIFEST).is_file():
        return None
    return ea._observations(root, ea.load_manifest(root)).get(run)


def _provenance_artifacts(body: dict[str, Any], commit: str) -> list[dict[str, Any]]:
    return [a for a in body.get("artifacts") or [] if a.get("name") == f"{ARTIFACT_PREFIX}{commit}"]


# --- the receipt (network, read-only) -------------------------------------------------------------


def members(data: bytes) -> dict[str, dict[str, Any]]:
    """name -> digest and size of every file in a zip, read in memory."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {info.filename: {"sha256": _sha(archive.read(info)), "bytes": info.file_size} for info in archive.infolist() if not info.is_dir()}


def observe_artifacts(root: Path, *, now: str | None = None, get: Any = None) -> dict[str, Any]:
    """Fetch each held run's provenance artifact and say what was served. Writes nothing."""
    get = get or ea._get
    runs: dict[str, Any] = {}
    before = (_load(root / RECEIPT) or {}).get("runs") or {}
    before_utc = (_load(root / RECEIPT) or {}).get("retrieved_utc")
    for run in obs.held_runs(root):
        observation = _observation(root, run)
        commit = (obs._run_facts(root, obs.HELD_DIR, run)).get("commit")
        listed = _provenance_artifacts(observation[1], str(commit)) if observation else []
        if len(listed) != 1:
            raise SystemExit(f"ci-held-owner-packet: the archive names {len(listed)} artifact(s) {ARTIFACT_PREFIX}{commit} for run {run}; nothing written")
        artifact_id = listed[0]["id"]
        code, meta = get(f"{ea.API}/repos/{ea.REPO}/actions/artifacts/{artifact_id}")
        if code != 200 or not isinstance(meta, dict):
            raise SystemExit(f"ci-held-owner-packet: GitHub answered {code} for artifact {artifact_id} of run {run}; nothing written")
        code_zip, data = get(f"{ea.API}/repos/{ea.REPO}/actions/artifacts/{artifact_id}/zip", raw=True)
        if code_zip != 200 or not isinstance(data, bytes):
            raise SystemExit(
                f"ci-held-owner-packet: GitHub answered {code_zip} for the zip of artifact {artifact_id} (expired: {meta.get('expired')}; "
                "a download needs GITHUB_TOKEN); nothing written"
            )
        earlier = before.get(run) or {}
        if earlier and earlier.get("zip_sha256") != _sha(data):
            raise SystemExit(
                f"ci-held-owner-packet: GitHub now serves a zip with SHA-256 {_sha(data)} for artifact {artifact_id} of run {run}, and the receipt of "
                f"{before_utc} has {earlier.get('zip_sha256')}; nothing written, the earlier receipt stands"
            )
        fetched_before = [*(earlier.get("fetched_before") or []), *([{"retrieved_utc": before_utc, "zip_sha256": earlier.get("zip_sha256")}] if earlier else [])]
        runs[run] = {
            **({"fetched_before": fetched_before} if fetched_before else {}),
            "artifact": {key: meta.get(key) for key in ("id", "name", "size_in_bytes", "digest", "expired", "created_at", "expires_at")},
            "api": f"{ea.API}/repos/{ea.REPO}/actions/artifacts/{artifact_id}",
            "zip_sha256": _sha(data),
            "zip_bytes": len(data),
            "members": members(data),
        }
    if not runs:
        raise SystemExit(f"ci-held-owner-packet: no run is held under {obs.HELD_DIR}/; nothing to observe")
    return {
        "schema": RECEIPT_SCHEMA,
        "written_by": OBSERVED_BY,
        "repository": ea.REPO,
        "retrieved_utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "what": (
            "what GitHub served for each held run's provenance artifact when it was fetched: the artifact as the API describes it, "
            "the SHA-256 of the zip, and the SHA-256 of every file in it. The zip is not kept"
        ),
        "runs": runs,
    }


# --- is the held evidence whole? ------------------------------------------------------------------


def completeness(root: Path) -> dict[str, Any]:
    """Per held run, every check with whether it holds. Reads committed files only."""
    receipt = _load(root / RECEIPT) or {}
    held_record = _load(root / obs.HELD_DIR / obs.HELD_RECORD) or {}
    listed_runs = gate.observed_runs(_load(root / gate.SNAPSHOT) or {})
    out: dict[str, Any] = {}
    for run in obs.held_runs(root):
        facts = obs._run_facts(root, obs.HELD_DIR, run)
        commit = str(facts.get("commit"))
        checks: list[dict[str, Any]] = []

        def add(name: str, holds: bool, detail: str, checks: list[dict[str, Any]] = checks) -> None:
            checks.append({"check": name, "holds": bool(holds), "detail": detail})

        files = facts["files"]
        add(
            "the three reports a run uploads are committed, and nothing else",
            sorted(files) == sorted(gate.KNOWN_REPORTS),
            ", ".join(sorted(files)) or "none",
        )
        recorded = ((held_record.get("held_runs") or {}).get(run) or {}).get("files")
        add(f"{obs.HELD_DIR}/{obs.HELD_RECORD} records these bytes", recorded == files, f"{len(files)} file(s)")
        listed = listed_runs.get(run)
        add(
            f"{gate.SNAPSHOT} lists the run on the commit its provenance record names",
            listed is not None and listed.get("head_sha") == commit,
            f"commit {commit[:12]}; recorded conclusion {(listed or {}).get('conclusion')}",
        )
        observation = _observation(root, run)
        body = observation[1] if observation else {}
        seen = body.get("run") or {}
        add(
            f"{ea.ARCHIVE}/ holds GitHub's answer for the run: finished, on that commit",
            observation is not None and seen.get("status") == "completed" and seen.get("head_sha") == commit,
            f"{observation[0]['object']}, retrieved {body.get('retrieved_utc')}; {seen.get('status')} / {seen.get('conclusion')}" if observation else "no observation",
        )
        add(
            "the archived observation object is named by the digest of its bytes",
            observation is not None and ea.is_object(root, observation[0]["object"]),
            observation[0]["object"] if observation else "no observation",
        )
        backed_by = []
        if observation:
            for rel in observation[0].get("backs") or []:
                backing = root / rel
                if backing.is_file() and run in ea._run_ids(backing.read_text(errors="replace")):
                    backed_by.append(rel)
        add(
            "the archived observation is filed as backing an archived report that names the run",
            observation is not None and bool(backed_by),
            f"{len(backed_by)} report(s)" if observation else "no observation",
        )
        add(
            "the archive and the run record give the run one conclusion",
            observation is not None and listed is not None and seen.get("conclusion") == listed.get("conclusion"),
            f"{seen.get('conclusion')} and {(listed or {}).get('conclusion')}",
        )
        artifacts = _provenance_artifacts(body, commit)
        archived_digest = str(artifacts[0].get("digest")) if len(artifacts) == 1 else None
        add(
            "the archived observation names one provenance artifact of that commit, with a digest",
            archived_digest is not None and archived_digest.startswith("sha256:"),
            f"{ARTIFACT_PREFIX}{commit[:12]}…: {archived_digest}",
        )
        got = (receipt.get("runs") or {}).get(run)
        add(f"{RECEIPT} has the run", got is not None, f"retrieved {receipt.get('retrieved_utc')}" if got else f"write it with `{OBSERVED_BY}` (network, read-only)")
        got = got or {}
        add(
            "the zip GitHub served has the digest the archived observation gives",
            archived_digest is not None and archived_digest == f"sha256:{got.get('zip_sha256')}" == (got.get("artifact") or {}).get("digest"),
            f"sha256:{got.get('zip_sha256')}",
        )
        served = {name: entry.get("sha256") for name, entry in (got.get("members") or {}).items()}
        add(
            "the files in the zip are the files committed, byte for byte, and no others",
            bool(served) and served == files,
            f"{sum(1 for name in files if served.get(name) == files[name])} of {len(files)} committed file(s) equal; {len(set(served) - set(files))} served and not committed",
        )
        fetched_before = got.get("fetched_before") or []
        if fetched_before:
            add(
                "every earlier dated fetch of the artifact served the same zip",
                all(f.get("zip_sha256") == got.get("zip_sha256") for f in fetched_before),
                f"{len(fetched_before)} earlier fetch(es): {', '.join(str(f.get('retrieved_utc')) for f in fetched_before)}",
            )
        out[run] = {
            "commit": commit,
            "machine": facts.get("machine"),
            "verdict": facts.get("verdict"),
            "files": files,
            "archive_observation": observation[0]["object"] if observation else None,
            "artifact": {
                "name": artifacts[0].get("name") if artifacts else None,
                "digest": archived_digest,
                "created_at": artifacts[0].get("created_at") if artifacts else None,
                "expires_at": (got.get("artifact") or {}).get("expires_at") or (artifacts[0].get("expires_at") if artifacts else None),
                "expired_when_fetched": (got.get("artifact") or {}).get("expired"),
                "fetched_utc": receipt.get("retrieved_utc") if got else None,
            },
            "checks": checks,
            "whole": all(c["holds"] for c in checks),
        }
    return out


# --- what each disposition does -------------------------------------------------------------------


def _scratch(root: Path, into: Path) -> Path:
    shutil.copytree(root / obs.OBSERVATIONS_DIR, into / obs.OBSERVATIONS_DIR)
    for rel in (gate.SNAPSHOT, obs.TOLERANCE_SOURCE):
        (into / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, into / rel)
    return into


def _run_gate(copy: Path, *args: str) -> tuple[int, str]:
    """(exit code, last line printed) of the gate's own `main` on a copy."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = gate.main(["--root", str(copy), *args])
    lines = [line for line in (out.getvalue() + err.getvalue()).splitlines() if line.strip()]
    return code, (lines[-1] if lines else "").replace(str(copy), "<copy>")


def _gate_reading(copy: Path) -> dict[str, Any]:
    findings, _ = gate.check(copy)
    code, last = _run_gate(copy)
    admit_code, _ = _run_gate(copy, "--admit-held")
    admitted = obs.collect(copy)
    rests_on: dict[str, Any] = {}
    for kind in pkg.COMPARED_KINDS:
        top = obs.largest(admitted, kind)
        spread = obs.machine_spread(admitted, kind)
        rests_on[kind] = {
            "tolerance": obs.TOLERANCE_OF[kind],
            "largest_committed": top.value if top else None,
            "largest_in": top.source if top else None,
            "machines_on_file": spread[1] if spread else None,
            "machine_spread": spread[0] if spread else None,
        }
    return {
        "held_after": obs.held_runs(copy),
        "admitted_after": [p.name for p in obs._run_directories(copy, obs.RUNS_DIR)],
        "gate_findings": findings,
        "gate_exit_code": code,
        "gate_last_line": last,
        "admit_held_exit_code": admit_code,
        "ends_not_closed": "NOT CLOSED" in last,
        "the_rule_reads": rests_on,
    }


def dispositions(root: Path) -> dict[str, Any]:
    held = obs.held_runs(root)
    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="held-run-packet-") as scratch:
        base = Path(scratch)
        retain = _scratch(root, base / "retain")
        out["retain"] = {
            "what": "nothing moves: the reports stay under " + obs.HELD_DIR + "/",
            "files_that_change": [],
            **_gate_reading(retain),
        }
        release = _scratch(root, base / "release")
        for run in held:
            shutil.move(str(release / obs.HELD_DIR / run), str(release / obs.RUNS_DIR / run))
        shutil.rmtree(release / obs.HELD_DIR, ignore_errors=True)
        rehearsal = pkg._rehearse(root) if held else {"options": {}}
        out["release"] = {
            "what": f"each held run is filed under {obs.RUNS_DIR}/ and {obs.HELD_DIR}/ is removed: the step D164 leaves to the owner",
            "files_that_change": [
                *[f"{obs.HELD_DIR}/{run}/ -> {obs.RUNS_DIR}/{run}/ (git mv)" for run in held],
                f"{obs.HELD_DIR}/{obs.HELD_RECORD} (git rm)",
                "tests/test_dinov2_tolerances.py (the held run's pins move to the admitted ones under their new paths; the tests that name a held run go)",
                f"{pkg.RECORD}, {pkg.RENDERING} (`{pkg.GENERATED_BY}`)",
                f"{PACKET_DIR}/, {RENDERING} (git rm: nothing is held, and `--check` says so)",
            ],
            **_gate_reading(release),
            "by_comparison": {
                option: {
                    "edits_the_rule": pkg.OPTIONS[option][3],
                    "refuses_after": verdict["refuses"],
                }
                for option, verdict in sorted(rehearsal["options"].items())
            },
            "by_comparison_from": f"scripts/dinov2_owner_decision.py::_rehearse, the rehearsal {pkg.RECORD} records; the owner's steps for each comparison are in {pkg.RENDERING}",
        }
        withdraw = _scratch(root, base / "withdraw")
        shutil.rmtree(withdraw / obs.HELD_DIR, ignore_errors=True)
        out["withdraw"] = {
            "what": f"the directory {obs.HELD_DIR}/ is removed and nothing is filed in its place: the reports leave the tree",
            "files_that_change": [
                *[f"{obs.HELD_DIR}/{run}/ (git rm)" for run in held],
                f"{obs.HELD_DIR}/{obs.HELD_RECORD} (git rm)",
                "tests/test_dinov2_tolerances.py (the held run's pins and the tests that name a held run go)",
                f"{pkg.RECORD}, {pkg.RENDERING} (`{pkg.GENERATED_BY}`)",
                f"{PACKET_DIR}/, {RENDERING} (git rm)",
            ],
            **_gate_reading(withdraw),
            "what_remains_of_the_run": (
                f"its listing in {gate.SNAPSHOT} for as long as that record keeps it, the archived observation under {ea.OBJECTS}/, "
                "the earlier commits of this history, and the artifact on GitHub until it expires"
            ),
        }
    return out


# --- the dispositions again, in clones that have this history ----------------------------------------


def rehearsal_input_files(root: Path) -> dict[str, str]:
    """The scripts whose outcomes a rehearsal records, each by digest."""
    return {rel: _sha((root / rel).read_bytes()) for rel in REHEARSAL_INPUT_FILES}


def rehearsal_report_files(root: Path) -> dict[str, str]:
    """Every held or admitted report byte string the rehearsal reads, each by digest."""
    out: dict[str, str] = {}
    for top in (obs.HELD_DIR, obs.RUNS_DIR):
        for path in sorted((root / top).rglob("*")) if (root / top).is_dir() else []:
            if path.is_file():
                out[path.relative_to(root).as_posix()] = _sha(path.read_bytes())
    return out


def rehearsal_inputs(root: Path) -> str:
    """One digest of the bytes a rehearsal is about: the reports, the tolerance source, and the gate programs."""
    lines = [f"report {rel} {digest}" for rel, digest in rehearsal_report_files(root).items()]
    lines += [f"program {rel} {digest}" for rel, digest in rehearsal_input_files(root).items()]
    return _sha("\n".join(lines).encode())


def rehearsal_input_drift(root: Path, stored: dict[str, Any] | None = None) -> dict[str, Any]:
    """Exactly which fingerprinted inputs of the stored rehearsal differ now.

    The aggregate `inputs_sha256` can say only that a rehearsal is stale. This comparison is the
    dependency detection the retake uses: gate/tolerance programs are compared against
    `input_files`, and v3 rehearsals also carry every report file under `report_files` so a report
    edit is named rather than hidden inside the aggregate.
    """
    stored = stored if stored is not None else (_load(root / REHEARSAL) or {})
    old_programs = {str(k): str(v) for k, v in (stored.get("input_files") or {}).items()}
    new_programs = rehearsal_input_files(root)
    old_reports = {str(k): str(v) for k, v in (stored.get("report_files") or {}).items()}
    new_reports = rehearsal_report_files(root)

    def diff(old: dict[str, str], new: dict[str, str]) -> dict[str, Any]:
        keys = sorted(set(old) | set(new))
        return {
            "changed": sorted(k for k in keys if k in old and k in new and old[k] != new[k]),
            "added": sorted(k for k in keys if k not in old and k in new),
            "removed": sorted(k for k in keys if k in old and k not in new),
        }

    programs = diff(old_programs, new_programs)
    reports = diff(old_reports, new_reports)
    return {
        "programs": programs,
        "report_files": reports,
        "report_fingerprint_recorded": bool(stored.get("report_files")),
        "stale": bool(any(programs.values()) or any(reports.values()) or not stored.get("report_files")),
    }


def evidence_hash_consequences(root: Path) -> dict[str, Any]:
    """Which downstream evidence hash bindings this packet's files move.

    The owner-decision dossier binds the packet byte for byte. This function does not make the
    dossier an oracle and does not regenerate it; it names the fingerprint consequence honestly so
    a retake cannot be mistaken for a no-op. Missing dossier evidence is reported, not invented.
    """
    dossier = _load(root / "docs/OWNER-DECISION-DOSSIER.json") or {}
    recorded = {str(e.get("file")): e for e in dossier.get("evidence") or [] if isinstance(e, dict)}
    rows: list[dict[str, Any]] = []
    for rel in (RECORD, RECEIPT, REHEARSAL, RENDERING):
        path = root / rel
        current = {"sha256": _sha(path.read_bytes()), "bytes": len(path.read_bytes())} if path.is_file() else None
        kept = recorded.get(rel)
        rows.append(
            {
                "file": rel,
                "bound_by": "docs/OWNER-DECISION-DOSSIER.json" if kept else "no committed dossier binding found",
                "current_sha256": current["sha256"] if current else None,
                "bound_sha256": kept.get("sha256") if kept else None,
                "binding_is_current": bool(current and kept and kept.get("sha256") == current["sha256"] and kept.get("bytes") == current["bytes"]),
            }
        )
    return {
        "files": rows,
        "stale": [row["file"] for row in rows if row["current_sha256"] is not None and not row["binding_is_current"]],
        "rollback": (
            "a mistaken retake is reversed only by a new commit that restores the prior rehearsal, packet and dossier bytes; "
            "the superseded rehearsal remains in git history and no pushed or archived evidence is rewritten"
        ),
    }


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def _changed(clone: Path) -> list[str]:
    """`git status --porcelain` of a clone, as `XY path` lines, sorted."""
    return sorted(line for line in _git(clone, "status", "--porcelain").splitlines() if line.strip())


def _gates_in(clone: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_HEAD_REF", "GITHUB_REF_NAME", "GITHUB_TOKEN")}
    for command in REHEARSAL_GATES:
        ran = subprocess.run([sys.executable, *command], cwd=clone, capture_output=True, text=True, env=env)
        printed = [line for line in (ran.stdout + ran.stderr).splitlines() if line.strip()]
        out[" ".join(command)] = {"exit_code": ran.returncode, "last_line": (printed[-1] if printed else "").replace(str(clone), "<clone>")}
    return out


def rehearse_in_history(root: Path, *, now: str | None = None) -> dict[str, Any]:
    """Each disposition applied with git in a clone of HEAD; what git says changed and what the gates exit with. Offline."""
    why_not = gate.history_available(root)
    if why_not:
        raise SystemExit(f"ci-held-owner-packet: cannot rehearse here: {why_not}")
    dirty = [line for line in _git(root, "status", "--porcelain").splitlines() if line.strip()]
    if dirty:
        raise SystemExit(f"ci-held-owner-packet: {len(dirty)} path(s) differ from the commit checked out; a clone is of the commit, so commit or put them aside first")
    held = obs.held_runs(root)
    if not held:
        raise SystemExit(f"ci-held-owner-packet: no run is held under {obs.HELD_DIR}/; there is no disposition to rehearse")
    head = _git(root, "rev-parse", "HEAD").strip()
    steps: dict[str, list[tuple[str, ...]]] = {
        "retain": [],
        "release": [*[("mv", f"{obs.HELD_DIR}/{run}", f"{obs.RUNS_DIR}/{run}") for run in held], ("rm", "-q", "-r", obs.HELD_DIR)],
        "withdraw": [("rm", "-q", "-r", obs.HELD_DIR)],
    }
    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="held-run-history-") as scratch:
        for name in DISPOSITIONS:
            clone = Path(scratch) / name
            subprocess.run(["git", "clone", "-q", "--shared", str(root), str(clone)], check=True, capture_output=True)
            for step in steps[name]:
                _git(clone, *step)
            after_step = _changed(clone)
            before = _gates_in(clone)
            env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_HEAD_REF", "GITHUB_REF_NAME", "GITHUB_TOKEN")}
            rewrites = {" ".join(c): subprocess.run([sys.executable, *c], cwd=clone, capture_output=True, text=True, env=env).returncode for c in REHEARSAL_REWRITES}
            after_rewrite = _changed(clone)
            gates_after_rewrite = _gates_in(clone)
            # The disposition is complete only when the packet that described the open choice is
            # gone as well. `retain` has no such step; for the other two this is the difference
            # between the gate refusing stale open-decision files and the post-decision state.
            completion_steps: list[tuple[str, ...]] = []
            if not obs.held_runs(clone):
                completion_steps = [("rm", "-q", "-r", PACKET_DIR), ("rm", "-q", RENDERING)]
                for step in completion_steps:
                    _git(clone, *step)
            after_completion = _changed(clone)
            out[name] = {
                "git_steps": [" ".join(("git", *step)) for step in steps[name]],
                "changed_by_the_step": after_step,
                "gates_after_the_step": before,
                "rewrites": rewrites,
                "changed_further_by_the_rewrites": [line for line in after_rewrite if line not in after_step],
                "gates_after_the_rewrites": gates_after_rewrite,
                "completion_steps": [" ".join(("git", *step)) for step in completion_steps],
                "changed_by_completion": [line for line in after_completion if line not in after_rewrite],
                "gates_after_completion": _gates_in(clone),
            }
    return {
        "schema": REHEARSAL_SCHEMA,
        "generated_by": REHEARSED_BY,
        "at_commit": head,
        "taken_utc": now or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs_sha256": rehearsal_inputs(root),
        "input_files": rehearsal_input_files(root),
        "report_files": rehearsal_report_files(root),
        "input_dependency_detection": "input_files fingerprints the gate/tolerance programs; report_files fingerprints every held or admitted report byte string; rehearsal_input_drift names added, removed and changed inputs instead of only comparing the aggregate digest",
        "retake_rollback": "if this retake itself is wrong, reverse it with a new commit restoring the prior rehearsal, packet and dependent dossier bytes; never rewrite the earlier committed rehearsal or any pushed evidence",
        "held_runs": held,
        "decision": NOT_DECIDED,
        "not_done_in_the_clones": "tests/test_dinov2_tolerances.py is not edited and no test is run; the commit a clone is of is the one named, so what a later commit changed in a gate is not in it",
        "dispositions": out,
    }


def rehearsal_errors(root: Path) -> tuple[list[str], list[str]]:
    """(findings, notes) for the stored rehearsal; absent is a note, stale or malformed is a finding."""
    stored = _load(root / REHEARSAL)
    if stored is None:
        return [], [f"no rehearsal in a clone with history is on file (`{REHEARSED_BY}`); the dispositions above ran on copies without it"]
    findings: list[str] = []
    needed = {"git_steps", "changed_by_the_step", "gates_after_the_step", "rewrites", "changed_further_by_the_rewrites", "gates_after_the_rewrites", "completion_steps", "changed_by_completion", "gates_after_completion"}
    if (
        stored.get("schema") != REHEARSAL_SCHEMA
        or sorted(stored.get("dispositions") or {}) != sorted(DISPOSITIONS)
        or stored.get("decision") != NOT_DECIDED
        or any(not needed <= set(d) for d in (stored.get("dispositions") or {}).values())
    ):
        findings.append(f"{REHEARSAL} is not a rehearsal of the three dispositions through completion that decides nothing")
        return findings, []
    if stored.get("inputs_sha256") != rehearsal_inputs(root) or stored.get("input_files") != rehearsal_input_files(root) or stored.get("report_files") != rehearsal_report_files(root):
        drift = rehearsal_input_drift(root, stored)
        parts: list[str] = []
        for label, group in (("gate/tolerance program", drift["programs"]), ("report", drift["report_files"])):
            changed = [f"{kind} {', '.join(group[kind])}" for kind in ("changed", "added", "removed") if group[kind]]
            if changed:
                parts.append(f"{label} input(s): " + "; ".join(changed))
        if not drift["report_fingerprint_recorded"]:
            parts.append("the stored rehearsal has no per-report fingerprint, so report drift cannot be isolated")
        detail = "; ".join(parts) or "the aggregate fingerprint differs"
        findings.append(f"{REHEARSAL} was taken on other reports, tolerance source or gate programs than the ones here ({detail}): retake it with `{REHEARSED_BY}`")
    if stored.get("held_runs") != obs.held_runs(root):
        findings.append(f"{REHEARSAL} is of held run(s) {stored.get('held_runs')}, not the ones held here")
    at = str(stored.get("at_commit"))
    if gate.history_available(root) is None and not (ea._is_commit(root, at) and ea._is_ancestor(root, at, "HEAD")):
        findings.append(f"{REHEARSAL} was taken at {at[:12]}, which this commit does not descend from")
    refusing = {name: sorted(g for g, v in d["gates_after_completion"].items() if v["exit_code"] != 0) for name, d in stored["dispositions"].items()}
    notes = [
        f"rehearsed in clones of {at[:12]} ({stored.get('taken_utc')}): after `{name}`, the rewrites and completion, {len(refusing[name])} of {len(REHEARSAL_GATES)} gate(s) refuse"
        + (f" ({', '.join(refusing[name])})" if refusing[name] else "")
        for name in DISPOSITIONS
    ]
    return findings, notes


# --- the record -----------------------------------------------------------------------------------


def build(root: Path) -> dict[str, Any]:
    held = obs.held_runs(root)
    whole = completeness(root)
    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "what": (
            "for each CI run whose reports are held (D164): whether the held evidence is whole, and what the unchanged gate does after "
            "each disposition, rehearsed on a scratch copy. Arithmetic and comparisons of committed files; the receipt alone was observed on GitHub"
        ),
        "decision": {
            "status": NOT_DECIDED if held else "nothing is held",
            "whose": "the repository's owner's, in a dated entry of docs/DECISIONS.md (D141, D164)",
            "written_here": "none",
        },
        "held_runs": held,
        "evidence": whole,
        "evidence_whole": bool(whole) and all(entry["whole"] for entry in whole.values()),
        "dispositions": dispositions(root) if held else {},
        **({"history_rehearsal": _load(root / REHEARSAL)} if held and (root / REHEARSAL).is_file() else {}),
        "not_stored": (
            "the held run's place in docs/CI-RUNS.json, the archived reports that name it, and how far docs/archive/ is behind the newest "
            "integration: they move with every integration and are computed by --status and --check"
        ),
    }


# --- what moves: computed, printed, never stored --------------------------------------------------


def run_record_margin(root: Path, run: str) -> dict[str, Any] | None:
    """Where the run record lists a run, and how many newer runs of that branch it can take before dropping it."""
    snapshot = _load(root / gate.SNAPSHOT) or {}
    cap = snapshot.get("runs_per_branch")
    for branch, record in sorted((snapshot.get("branches") or {}).items()):
        runs = record.get("runs") or []
        mine = next((r for r in runs if str(r.get("id")) == run), None)
        if mine is None:
            continue
        at_least_as_new = sum(1 for r in runs if str(r.get("created_at")) >= str(mine.get("created_at")))
        return {
            "branch": branch,
            "listed": len(runs),
            "kept_per_branch": cap,
            "newest_rank": at_least_as_new,
            "newer_runs_before_it_drops": (cap - at_least_as_new) if isinstance(cap, int) else None,
        }
    return None


def reports_naming(root: Path, run: str) -> list[dict[str, Any]]:
    if not (root / ea.MANIFEST).is_file():
        return []
    manifest = ea.load_manifest(root)
    return [
        {"wave": int(e["wave"]), "role": str(e.get("role")), "object": e["object"]}
        for e in manifest["objects"]
        if e["kind"] == ea.REPORT and (root / e["object"]).is_file() and run in ea._run_ids((root / e["object"]).read_text())
    ]


def archive_lag(root: Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    """The newest integration this tree is of against the newest wave the archive holds closed."""
    manifest = ea.load_manifest(root)
    wave, where = ea.integration_wave(root, env)
    closures = ea.wave_closure(root, manifest)
    closed = [int(c["wave"]) for c in closures if c["state"] == ea.CLOSED]
    newest = max(closed) if closed else None
    # The run record is retaken at a close, and a branch cut from an integrated head is not named
    # like one: both can name an older wave than the archive already holds reports of. A report
    # of wave N about an ancestor of this commit shows the tree is of that integration at least.
    reported = [int(c["wave"]) for c in closures if c["commits"] and (gate.history_available(root) is not None or all(ea._is_commit(root, x) and ea._is_ancestor(root, x, "HEAD") for x in c["commits"]))]
    if reported and (wave is None or max(reported) > wave):
        wave, where = max(reported), f"{ea.ARCHIVE}/ holds a report of it about a commit this one descends from; the run record names an older wave or none"
    open_waves = {int(c["wave"]): str(c["state"]) for c in closures if c["state"] != ea.CLOSED and int(c["wave"]) >= ea.FIRST_COMPLETE_WAVE}
    return {
        "integration_wave": wave,
        "read_from": where,
        "newest_closed_wave": newest,
        "lag": (wave - newest) if wave is not None and newest is not None else None,
        "open_waves": open_waves,
        "next_command": (
            f"make evidence-archive-close WAVE={wave} REPORTS=<dir holding {ea.PROJECT}-integration.md and {ea.PROJECT}-verifier.md>"
            if wave is not None and newest is not None and wave > newest
            else None
        ),
    }


def cited_files(root: Path) -> list[dict[str, Any]]:
    """For the newest archived wave: every scratch file or work directory its reports name in backticks, and what the archive says of it.

    The reading is `scripts/evidence_archive.py::citation_coverage`'s: held, declared not held
    (rule 13 of the archive), or neither.
    """
    return [
        {"wave": c["wave"], "role": c["role"], "cited_as": c["cited_as"], "archived": c["state"] == "held", "state": c["state"]}
        for c in ea.citation_coverage(root, ea.load_manifest(root))
    ]


def status(root: Path, env: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    """(findings, lines to print) for the facts that are not stored."""
    findings: list[str] = []
    notes: list[str] = []
    why_not = gate.history_available(root)
    consequences = evidence_hash_consequences(root)
    if consequences["stale"]:
        notes.append(
            "evidence hashes: retaking or regenerating this packet moves the owner dossier's byte binding for "
            + ", ".join(consequences["stale"])
            + "; regenerate the dossier after the packet retake, or roll both back together"
        )
    else:
        notes.append("evidence hashes: the owner dossier's byte bindings of this packet are current")
    notes.append("evidence rollback: " + str(consequences["rollback"]))
    for run in obs.held_runs(root):
        margin = run_record_margin(root, run)
        if margin is None:
            findings.append(f"run {run} is held and {gate.SNAPSHOT} does not list it: the gate's rule 1 refuses a report of a run the record does not have")
        else:
            notes.append(
                f"run {run}: {gate.SNAPSHOT} lists it under {margin['branch']}, {margin['newest_rank']} of {margin['listed']} from the newest, "
                f"{margin['kept_per_branch']} kept per branch: {margin['newer_runs_before_it_drops']} newer run(s) of that branch before a retake drops it"
            )
            if isinstance(margin["newer_runs_before_it_drops"], int) and margin["newer_runs_before_it_drops"] < 0:
                findings.append(f"run {run} is beyond the {margin['kept_per_branch']} runs {gate.SNAPSHOT} keeps of {margin['branch']}: the next retake drops it")
        naming = reports_naming(root, run)
        observation = _observation(root, run)
        notes.append(
            f"run {run}: named by {len(naming)} archived report(s) (waves {', '.join(str(w) for w in sorted({n['wave'] for n in naming})) or 'none'}); "
            f"observation in the archive: {'yes' if observation else 'no'}"
        )
        if naming and observation is None:
            findings.append(f"run {run} is named by an archived report and the archive holds no observation of it")
        if why_not is None:
            provenance = _load(root / obs.HELD_DIR / run / obs.PROVENANCE) or {}
            digest_findings, matched = gate.check_digests(root, run, provenance)
            findings += digest_findings
            notes.append(f"run {run}: artifact digests in its provenance record against the bytes at its commit: {matched}")
        else:
            notes.append(f"run {run}: artifact digests NOT checked against the commit: {why_not}")
    if (root / ea.MANIFEST).is_file():
        lag = archive_lag(root, env)
        if lag["integration_wave"] is None or lag["newest_closed_wave"] is None:
            notes.append(f"archive: lag not computed ({lag['read_from']})")
        else:
            notes.append(
                f"archive: the newest integration this tree is of is wave {lag['integration_wave']} ({lag['read_from']}); the newest wave closed in "
                f"{ea.ARCHIVE}/ is wave {lag['newest_closed_wave']}: {lag['lag']} wave(s) behind"
            )
            if lag["next_command"]:
                notes.append(f"archive: when wave {lag['integration_wave']}'s two reports exist: `{lag['next_command']}` (network, read-only)")
            if lag["lag"] > MAX_ARCHIVE_LAG:
                findings.append(
                    f"{ea.ARCHIVE}/ is {lag['lag']} waves behind the integration of wave {lag['integration_wave']}; one is the most the order of events needs (rule 11)"
                )
        for wave, state in sorted(archive_lag(root, env)["open_waves"].items()):
            notes.append(f"archive: wave {wave} is {state}")
        for cited in cited_files(root):
            notes.append(
                f"archive: wave {cited['wave']} {cited['role'].replace('-', ' ')} names `{cited['cited_as']}`: "
                + {"held": "held as a cited file", "declared not held": "declared not held in the archive's manifest; the claim rests on the report alone"}.get(
                    cited["state"], "neither held nor declared not held (`make evidence-archive-cite` or `make evidence-archive-not-held`)"
                )
            )
    return findings, notes


# --- rendering ------------------------------------------------------------------------------------


def _g(value: Any) -> str:
    return "none" if value is None else f"{value:.3g}" if isinstance(value, float) else str(value)


def render_markdown(record: dict[str, Any]) -> str:
    lines = [
        "# The held CI run: what the owner's decision rests on, and what each disposition does",
        "",
        f"Generated by `{GENERATED_BY}` from `{RECORD}`; do not edit. `python3 scripts/ci_held_owner_packet.py --check` refuses if either is not what the committed files give now.",
        "",
        f"**{record['decision']['status']}.** The decision is {record['decision']['whose']}. Entries written here: {record['decision']['written_here']}. "
        f"Nothing below recommends a disposition. Which comparison between machines the rule makes is a separate question with its own package, `{pkg.RENDERING}`.",
        "",
    ]
    if not record["held_runs"]:
        lines += [f"No run is filed under `{obs.HELD_DIR}/`. This page and `{PACKET_DIR}/` have nothing to describe and are removed with the step that emptied it.", ""]
        return "\n".join(lines)
    lines += ["## Is the held evidence whole?", ""]
    for run, entry in record["evidence"].items():
        artifact = entry["artifact"]
        lines += [
            f"### Run {run}",
            "",
            f"Commit `{entry['commit']}`; runner `{entry['machine']}`; the run's own verdict: {entry['verdict']}. "
            f"Whole: **{'yes' if entry['whole'] else 'no'}** ({sum(1 for c in entry['checks'] if c['holds'])} of {len(entry['checks'])} checks hold).",
            "",
            "| check | holds | detail |",
            "|---|---|---|",
            *[f"| {c['check']} | {'yes' if c['holds'] else '**no**'} | {c['detail']} |" for c in entry["checks"]],
            "",
            "| file | SHA-256 |",
            "|---|---|",
            *[f"| `{obs.HELD_DIR}/{run}/{name}` | `{digest}` |" for name, digest in entry["files"].items()],
            "",
            f"**Until when the bytes can be fetched again.** The artifact `{artifact['name']}` was created {artifact['created_at']} and GitHub gives its expiry as "
            f"**{artifact['expires_at']}** (expired when fetched on {artifact['fetched_utc']}: {'yes' if artifact['expired_when_fetched'] else 'no'}). "
            f"After that the comparison in `{RECEIPT}` cannot be repeated by anyone; the receipt, the archived observation "
            f"(`{entry['archive_observation']}`) and the committed files are what is left.",
            "",
        ]
    lines += [
        "## What each disposition does",
        "",
        f"Each was applied to a scratch copy of `{obs.OBSERVATIONS_DIR}/`, `{gate.SNAPSHOT}` and `{obs.TOLERANCE_SOURCE}` and read by the unchanged gate. "
        "The copy has no git history, so the gate does not compare artifact digests with their commits there; the committed tree's gate does.",
        "",
        "| disposition | gate findings | `make check-ci-observations` exits | ends with NOT CLOSED | `make check-ci-observations-admit-held` exits | held after | admitted after |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in DISPOSITIONS:
        d = record["dispositions"][name]
        lines.append(
            f"| `{name}` | {len(d['gate_findings'])} | {d['gate_exit_code']} | {'yes' if d['ends_not_closed'] else 'no'} | {d['admit_held_exit_code']} | "
            f"{', '.join(d['held_after']) or 'none'} | {len(d['admitted_after'])} run(s) |"
        )
    lines.append("")
    for name in DISPOSITIONS:
        d = record["dispositions"][name]
        lines += [f"### `{name}`", "", f"{d['what'][0].upper()}{d['what'][1:]}.", ""]
        lines += ["The gate's findings:", "", *[f"- {finding}" for finding in d["gate_findings"]], ""] if d["gate_findings"] else ["The gate raises no finding.", ""]
        lines += [f"Its last line: `{d['gate_last_line']}`", "", "What the rule then reads:", "", "| tolerance | largest committed difference | read from | machines on file | spread between them |", "|---|---|---|---|---|"]
        for kind in d["the_rule_reads"].values():
            lines.append(f"| `{kind['tolerance']}` | {_g(kind['largest_committed'])} | `{kind['largest_in']}` | {_g(kind['machines_on_file'])} | {_g(kind['machine_spread'])} |")
        lines.append("")
        if d["files_that_change"]:
            lines += ["Files that change:", "", *[f"- {item}" for item in d["files_that_change"]], ""]
        else:
            lines += ["No file changes.", ""]
        if "by_comparison" in d:
            lines += [
                "After this step, by the comparison between machines the rule makes:",
                "",
                "| comparison | edits the rule | refuses after the step |",
                "|---|---|---|",
                *[f"| `{option}` | {'yes' if v['edits_the_rule'] else 'no'} | {'yes' if v['refuses_after'] else 'no'} |" for option, v in d["by_comparison"].items()],
                "",
                f"From {d['by_comparison_from']}.",
                "",
            ]
        if "what_remains_of_the_run" in d:
            lines += [f"What remains of the run: {d['what_remains_of_the_run']}.", ""]
    rehearsal = record.get("history_rehearsal")
    if rehearsal:
        lines += [
            "## The same steps in clones that have this history",
            "",
            f"From `{REHEARSAL}` (`{REHEARSED_BY}`), taken {rehearsal['taken_utc']} in clones of commit `{rehearsal['at_commit']}`. Each step was applied with git;",
            "the paths are what `git status --porcelain` then listed, not a list typed here, and each exit code is a committed gate's in that clone.",
            f"Not done there: {rehearsal['not_done_in_the_clones']}.",
            "",
        ]
        for name in DISPOSITIONS:
            d = rehearsal["dispositions"][name]
            lines += [f"### `{name}`, in a clone", "", "Steps: " + ("; ".join(f"`{step}`" for step in d["git_steps"]) or "none") + ".", ""]
            lines += ["Changed by the step:", "", *[f"- `{line}`" for line in d["changed_by_the_step"]], ""] if d["changed_by_the_step"] else ["The step changes no path.", ""]
            lines += ["Changed further when the two generated records are rewritten (" + ", ".join(f"`{c}` exit {code}" for c, code in d["rewrites"].items()) + "):", "", *[f"- `{line}`" for line in d["changed_further_by_the_rewrites"]], ""] if d["changed_further_by_the_rewrites"] else ["Rewriting the two generated records changes no further path (" + ", ".join(f"`{c}` exit {code}" for c, code in d["rewrites"].items()) + ").", ""]
            lines += ["Completion steps: " + ("; ".join(f"`{step}`" for step in d["completion_steps"]) or "none") + ".", ""]
            lines += ["Changed by completion:", "", *[f"- `{line}`" for line in d["changed_by_completion"]], ""] if d["changed_by_completion"] else ["Completion changes no further path.", ""]
            lines += ["| gate | exit after the step | exit after the rewrites | exit after completion | its last line after completion |", "|---|---|---|---|---|"]
            for command, after in d["gates_after_completion"].items():
                lines.append(f"| `{command}` | {d['gates_after_the_step'][command]['exit_code']} | {d['gates_after_the_rewrites'][command]['exit_code']} | {after['exit_code']} | `{after['last_line']}` |")
            lines.append("")
    lines += [
        "## What is not on this page",
        "",
        f"- {record['not_stored'][0].upper()}{record['not_stored'][1:]}.",
        "- A reason for any disposition, and the entry that states one.",
        "- Whether the runner measured correctly: the receipt compares bytes with bytes.",
        "- Anything about a machine that is not on file.",
        "",
    ]
    return "\n".join(lines)


def check(root: Path, env: dict[str, str] | None = None) -> tuple[list[str], list[str]]:
    findings: list[str] = []
    held = obs.held_runs(root)
    if not held:
        for rel in (RECORD, RECEIPT, REHEARSAL, RENDERING):
            if (root / rel).exists():
                findings.append(f"{rel} describes a held run and none is filed under {obs.HELD_DIR}/: remove it with the step that emptied the directory")
        return findings, [f"no run is held under {obs.HELD_DIR}/"]
    record = build(root)
    for rel, wanted in ((RECORD, _dump(record)), (RENDERING, render_markdown(record))):
        path = root / rel
        if not path.is_file():
            findings.append(f"{rel} is missing: write it with `{GENERATED_BY}`")
        elif path.read_text() != wanted:
            findings.append(f"{rel} is not what the committed files give now: regenerate it with `{GENERATED_BY}`")
    stray = sorted(p.name for p in (root / PACKET_DIR).iterdir() if (root / PACKET_DIR).is_dir() and f"{PACKET_DIR}/{p.name}" not in (RECORD, RECEIPT, REHEARSAL)) if (root / PACKET_DIR).is_dir() else []
    if stray:
        findings.append(f"{PACKET_DIR}/ holds {', '.join(stray)}: it holds the record, the receipt and the rehearsal, nothing else")
    receipt = _load(root / RECEIPT) or {}
    extra = sorted(set(receipt.get("runs") or {}) - set(held))
    if extra:
        findings.append(f"{RECEIPT} has run(s) {', '.join(extra)} that are not held")
    for run, entry in record["evidence"].items():
        findings += [f"run {run}: does not hold: {c['check']} ({c['detail']})" for c in entry["checks"] if not c["holds"]]
    status_findings, notes = status(root, env)
    rehearsal_findings, rehearsal_notes = rehearsal_errors(root)
    return findings + status_findings + rehearsal_findings, notes + rehearsal_notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_REPO_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help=f"write {RECORD} and {RENDERING}, then check")
    group.add_argument("--check", action="store_true", help="refuse if either is not what is computed now or the held evidence is not whole")
    group.add_argument("--status", action="store_true", help="print what is not stored; refuse nothing but what --check would")
    group.add_argument("--observe-artifacts", action="store_true", help=f"NETWORK, read-only: write {RECEIPT}")
    group.add_argument("--rehearse-in-history", action="store_true", help=f"offline, minutes: write {REHEARSAL}")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.rehearse_in_history:
        rehearsal = rehearse_in_history(root)
        (root / REHEARSAL).write_text(_dump(rehearsal))
        print(f"ci-held-owner-packet: wrote {REHEARSAL}, taken in clones of {rehearsal['at_commit'][:12]}; {NOT_DECIDED}")
        return 0
    if args.observe_artifacts:
        receipt = observe_artifacts(root)
        (root / PACKET_DIR).mkdir(parents=True, exist_ok=True)
        (root / RECEIPT).write_text(_dump(receipt))
        print(f"ci-held-owner-packet: wrote {RECEIPT} ({len(receipt['runs'])} run(s)); then `{GENERATED_BY}`")
        return 0
    if args.write and obs.held_runs(root):
        record = build(root)
        (root / PACKET_DIR).mkdir(parents=True, exist_ok=True)
        (root / RECORD).write_text(_dump(record))
        (root / RENDERING).write_text(render_markdown(record))
        print(f"ci-held-owner-packet: wrote {RECORD} and {RENDERING}")
    findings, notes = status(root) if args.status else check(root)
    for note in notes:
        print(f"ci-held-owner-packet: {note}")
    for finding in findings:
        print(f"ci-held-owner-packet: {finding}", file=sys.stderr)
    if findings:
        print(f"ci-held-owner-packet: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    held = obs.held_runs(root)
    if held and not args.status:
        print(f"ci-held-owner-packet: {RECORD} and {RENDERING} are what the committed files give; the held evidence is whole.")
    if held:
        print(
            f"ci-held-owner-packet: {NOT_DECIDED}: run(s) {', '.join(held)} are held; this record states what each disposition does and chooses none. "
            "The dated entry is the owner's (D141, D164)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
