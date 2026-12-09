"""Portable evidence-path successors and the hosted validation-log cascade (D339).

The historical spelling of a cited file is evidence and is not edited. These tests pin the
forward correction: a successor reference is a content-addressed archive object, validation-log
comparison excludes machine-local paths, and an artifact listing in a committed run observation
is a repeatable cascade work item rather than a log that exists only on one machine.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts"))

import evidence_archive as ea  # noqa: E402
import evidence_path_portability as ep  # noqa: E402
import validation_log as vlog  # noqa: E402
from tests.test_validation_log_hosted_artifact import ARTIFACT_ID, HEAD, NOW, RUN, artifact_meta, canonical_log, fake_get_for, zip_bytes  # noqa: E402

ZERO = "0" * 40


def canonical(head: str = ZERO, *, exe: str = "/machine/a/python", cwd: str = "/machine/a/repo", rc: int = 2) -> str:
    return (
        f"validation-log-v2 start=2026-01-01T00:00:00Z head={head} python=Python 3.11.18 "
        f"python_executable={exe} cwd={cwd} worktree=clean command=make validate\n"
        "body\n"
        f"validation-log-v2 rc={rc} end=2026-01-01T00:00:01Z\n"
    )


def test_portable_execution_key_ignores_machine_paths_but_never_replaces_byte_identity() -> None:
    first = canonical(exe="/home/one/.venv/bin/python", cwd="/home/one/repo")
    second = canonical(exe="/opt/other/python", cwd="/tmp/other/repo")
    assert vlog.validate_text(first) == [] and vlog.validate_text(second) == []
    assert vlog.portable_execution_key(first) == vlog.portable_execution_key(second)
    assert vlog.portable_execution_key(first) == {
        "head": ZERO,
        "python": "Python 3.11.18",
        "worktree": "clean",
        "command": "make validate",
        "rc": "2",
    }
    assert hashlib.sha256(first.encode()).hexdigest() != hashlib.sha256(second.encode()).hexdigest()
    assert vlog.machine_local_provenance(first) == {"python_executable": "/home/one/.venv/bin/python", "cwd": "/home/one/repo"}
    assert vlog.portable_execution_key("not a log\n") is None
    assert vlog.machine_local_provenance("not a log\n") is None


def test_citation_successor_rows_correct_machine_paths_without_rewriting_absence() -> None:
    report = "docs/archive/objects/" + "1" * 64 + ".md"
    obj = "docs/archive/objects/" + "2" * 64 + ".log"
    digest = "2" * 64
    manifest: dict[str, Any] = {
        "objects": [
            {"kind": ea.REPORT, "object": report, "wave": 27, "role": "independent-verifier-report"},
            {
                "kind": ea.CITED,
                "object": obj,
                "sha256": digest,
                "cited_by": report,
                "cited_as": "/home/ubuntu/machine-only/validate.log",
                "source": {"file_name": "validate.log"},
            },
        ],
        "not_held": [
            {"cited_by": report, "cited_as": "/tmp/gone/validate.log", "reason": "removed", "recorded": {"at_commit": ZERO, "utc": "2026-01-01T00:00:00Z"}}
        ],
    }
    rows = ep.citation_successor_rows(manifest)
    archived = next(row for row in rows if row["state"] == "archived")
    assert archived["path_class"] == "machine-local-absolute"
    assert archived["successor_reference"] == f"{obj} (sha256:{digest})"
    absent = next(row for row in rows if row["state"] == "declared-not-held")
    assert absent["cited_as"] == "/tmp/gone/validate.log" and absent["successor_reference"] is None
    assert ep.citation_path_class(".git/w27-verify/") == "checkout-local-git"
    assert ep.citation_path_class("validate.log") == "bare-file-name"


def _write_run_observation(root: Path, data: bytes) -> None:
    objects = root / ea.OBJECTS
    objects.mkdir(parents=True)
    body = {
        "schema": ea.RUN_SCHEMA,
        "repository": ea.REPO,
        "retrieved_utc": NOW,
        "run": {"id": RUN, "head_sha": HEAD, "head_branch": "integrated", "status": "completed", "conclusion": "failure"},
        "jobs": [],
        "artifacts": [artifact_meta(data)],
        "log_excerpts": [],
    }
    raw = json.dumps(body, indent=2, sort_keys=True).encode()
    rel = f"{ea.OBJECTS}/{hashlib.sha256(raw).hexdigest()}.json"
    (root / rel).write_bytes(raw)
    manifest = {"schema": ea.SCHEMA, "objects": [{"kind": ea.RUN, "object": rel, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "title": f"run {RUN}"}], "settlements": [], "not_held": []}
    (root / ea.MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def test_the_cascade_turns_a_committed_artifact_listing_into_a_repeatable_served_zip_observation(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    data = zip_bytes()
    _write_run_observation(root, data)
    manifest = ea.load_manifest(root)
    plan = ea.validation_log_cascade_plan(root, manifest)
    assert [row["state"] for row in plan] == ["artifact-listed-not-archived"]
    assert plan[0]["listed_artifact"]["id"] == ARTIFACT_ID

    dry = ea.cascade_validation_logs(root, dry_run=True)
    assert dry["targets"] and not dry["archived"]
    assert not any((root / ea.OBJECTS).glob("*.zip"))

    result = ea.cascade_validation_logs(root, now=NOW, get=fake_get_for(data))
    assert result["failed"] == [] and result["remaining"] == []
    assert len(result["archived"]) == 1
    archived = root / result["archived"][0]["object"]
    assert archived.read_bytes() == data and archived.suffix == ".zip"
    assert ea.validation_log_cascade_plan(root, ea.load_manifest(root))[0]["state"] == "archived"
    again = ea.cascade_validation_logs(root, now=NOW, get=fake_get_for(data))
    assert again["targets"] == again["archived"] == again["failed"] == again["remaining"] == []


def _git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
    }
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def test_a_structurally_malformed_served_artifact_is_recorded_as_negative_evidence_not_hidden(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "seed").write_text("seed")
    _git(root, "add", "seed")
    _git(root, "commit", "-q", "-m", "seed")
    head = _git(root, "rev-parse", "HEAD")

    good_shape = canonical_log().decode("utf-8")
    malformed_payload = (good_shape.splitlines()[0] + "\noutput ended before the trailer\n").encode()
    data = zip_bytes(malformed_payload)
    _write_run_observation(root, data)

    result = ea.cascade_validation_logs(root, now=NOW, get=fake_get_for(data))
    assert result["archived"] == [] and result["failed"] == [] and len(result["rejected"]) == 1
    assert "last line" in result["rejected"][0]["first_failure"]
    assert not list((root / ea.OBJECTS).glob("*.zip"))
    manifest = ea.load_manifest(root)
    row = ea.validation_log_cascade_plan(root, manifest)[0]
    assert row["state"] == "artifact-rejected-not-validation-evidence"
    assert ea.validation_log_cascade_rejection_errors(root, manifest, head=head) == []
    rejection = manifest[ea.CASCADE_REJECTIONS][0]
    assert rejection["artifact"]["id"] == ARTIFACT_ID and rejection["recorded"]["at_commit"] == head
    assert rejection["meaning"].endswith("not validation evidence")

    broken = json.loads(json.dumps(manifest))
    broken[ea.CASCADE_REJECTIONS][0]["artifact"]["digest"] = "sha256:" + "0" * 64
    assert any("artifact id, name or digest" in finding for finding in ea.validation_log_cascade_rejection_errors(root, broken, head=head))


def test_the_portability_gate_is_current_and_zero_gap_only_after_the_cascade(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    data = zip_bytes()
    _write_run_observation(root, data)
    before = ep.build(root)
    assert any(f"run {RUN} lists validation-log artifact" in finding for finding in before["blocking_findings"])
    ea.cascade_validation_logs(root, now=NOW, get=fake_get_for(data))
    after = ep.build(root)
    assert after["blocking_findings"] == []
    ep.write(root)
    assert ep.check(root) == []
    cascade_json = json.loads((root / ep.OUT_JSON).read_text())
    row = next(row for row in cascade_json["hosted_validation_logs"] if row["run"] == RUN)
    assert row["machine_local_provenance"]["cwd"] == "/home/runner/work/vernier/vernier"
    assert row["portable_execution_key"]["head"] == HEAD
    assert "cwd" not in row["portable_execution_key"] and "python_executable" not in row["portable_execution_key"]


def test_the_committed_portability_artifact_is_current_and_the_controls_are_wired() -> None:
    assert ep.check(_REPO) == []
    makefile = (_REPO / "Makefile").read_text()
    validate = next(line for line in makefile.splitlines() if line.startswith("validate:"))
    assert "check-evidence-path-portability" in validate
    assert "evidence-archive-cascade-validation-logs" in makefile
    guide = (_REPO / "docs" / "VALIDATION-LOGS.md").read_text()
    assert "docs/archive/objects/<sha256><suffix> (sha256:<digest>)" in guide
    assert "machine-local paths" in guide
    data = json.loads((_REPO / ep.OUT_JSON).read_text())
    assert data["blocking_findings"] == []
    assert data["summary"]["hosted_cascade"]["artifact_listed_not_archived"] == 0
    newest = data["policy"]["newest_archived_wave"]
    assert all(row["state"] != "neither" for row in data["citation_coverage"] if row["wave"] == newest)
