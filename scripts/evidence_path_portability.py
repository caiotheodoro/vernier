#!/usr/bin/env python3
"""Portable successor references for evidence paths, and the validation-log cascade state.

Reports written on one machine cite paths such as `/tmp/w15-runbook.log` or
`/home/ubuntu/.../content.txt`. Those words are historical evidence and are never edited, but
they are not references a later machine can resolve. This script derives the successor reference
that *is* portable: the content-addressed archive object when the file was archived, or the
fixed `not held` declaration when it was not. It also inventories validation logs, separating
the execution fields that can be compared across machines from the machine-local paths in their
provenance, and exposes the hosted validation-log artifact cascade derived by
`scripts/evidence_archive.py`.

    python3 scripts/evidence_path_portability.py --write
    python3 scripts/evidence_path_portability.py --check

The generated files are `docs/observations/evidence-path-portability/cascade.json` and `.md`.
`--check` is offline. It fails when either file is not the current rendering, when a scratch
citation of the newest archived wave is neither held nor declared not held, or when a validation
artifact listed by an archived run observation has not been cascaded into the archive.
Canonical-format enforcement for archive-cited validation logs remains rule 14 of
`scripts/evidence_archive.py`; this gate inventories other tracked command logs without reclassifying
them as full validation evidence. It does not rewrite historical reports and does not treat an
unresolved historical citation as if it were archived evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import evidence_archive as ea  # noqa: E402
import validation_log as vlog  # noqa: E402

OUT_JSON = Path("docs/observations/evidence-path-portability/cascade.json")
OUT_MD = Path("docs/observations/evidence-path-portability/cascade.md")
SCHEMA = "vernier.evidence_path_portability.v1"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def _tracked_files(root: Path) -> list[str]:
    proc = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=False)
    if proc.returncode != 0:
        return []
    return sorted(part.decode("utf-8", errors="replace") for part in proc.stdout.split(b"\0") if part)


def citation_path_class(words: str) -> str:
    """The portability class of a report's spelling, not a judgement of the report."""
    if words.startswith("/"):
        return "machine-local-absolute"
    if words.startswith(".git/") or words == ".git":
        return "checkout-local-git"
    if words.endswith("/"):
        return "relative-directory"
    if "/" in words:
        return "relative-path"
    return "bare-file-name"


def portable_successor(object_path: str | None, digest: str | None) -> str | None:
    """The fixed successor-reference form a later report can use."""
    if object_path is None or digest is None:
        return None
    return f"{object_path} (sha256:{digest})"


def _report_index(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(e.get("object")): e for e in manifest["objects"] if e.get("kind") == ea.REPORT}


def citation_successor_rows(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """One portable-successor row for every explicit cited-file citation in the archive."""
    reports = _report_index(manifest)
    rows: list[dict[str, Any]] = []
    for entry in manifest["objects"]:
        if entry.get("kind") != ea.CITED:
            continue
        object_path = str(entry.get("object"))
        digest = str(entry.get("sha256"))
        for report_path, words, file_name in ea._citation_rows(entry):
            report = reports.get(report_path) or {}
            rows.append(
                {
                    "wave": report.get("wave"),
                    "role": report.get("role"),
                    "report": report_path,
                    "cited_as": words,
                    "path_class": citation_path_class(words),
                    "file_name": file_name,
                    "state": "archived",
                    "object": object_path,
                    "sha256": digest,
                    "successor_reference": portable_successor(object_path, digest),
                }
            )
    for declaration in manifest.get("not_held") or []:
        report_path = str(declaration.get("cited_by"))
        report = reports.get(report_path) or {}
        words = str(declaration.get("cited_as"))
        rows.append(
            {
                "wave": report.get("wave"),
                "role": report.get("role"),
                "report": report_path,
                "cited_as": words,
                "path_class": citation_path_class(words),
                "file_name": None,
                "state": "declared-not-held",
                "reason": declaration.get("reason"),
                "object": None,
                "sha256": None,
                "successor_reference": None,
            }
        )
    return sorted(rows, key=lambda row: (str(row.get("wave")), str(row.get("role")), str(row["cited_as"]), str(row.get("file_name")), str(row.get("object"))))


def validation_log_row(path: str, data: bytes, *, origin: str, object_path: str | None = None) -> dict[str, Any]:
    text = data.decode("utf-8", errors="replace")
    problems = vlog.validate_text(text)
    digest = sha256(data)
    canonical = not problems
    row: dict[str, Any] = {
        "origin": origin,
        "path": path,
        "object": object_path,
        "sha256": digest,
        "bytes": len(data),
        "status": "canonical-validation-log-v2" if canonical else "not-canonical-validation-log-v2",
        "format_findings": problems,
        "portable_execution_key": vlog.portable_execution_key(text) if canonical else None,
        "machine_local_provenance": vlog.machine_local_provenance(text) if canonical else None,
        "successor_reference": portable_successor(object_path or path, digest),
    }
    return row


def tracked_validation_log_rows(root: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Canonical/legacy validation logs among tracked `.log` files, keyed by content digest."""
    object_by_path = {str(e.get("object")): e for e in manifest["objects"]}
    rows: list[dict[str, Any]] = []
    for rel in _tracked_files(root):
        if not rel.endswith(".log"):
            continue
        path = root / rel
        if not path.is_file():
            continue
        data = path.read_bytes()
        text_head = data[:64].decode("utf-8", errors="replace")
        entry = object_by_path.get(rel)
        evidence_name = str((entry.get("source") or {}).get("file_name")) if entry is not None else Path(rel).name
        if not vlog.is_validation_log_name(evidence_name) and not text_head.startswith(vlog.FORMAT):
            continue
        origin = "archive-object" if entry is not None else "tracked-evidence-log"
        rows.append(validation_log_row(rel, data, origin=origin, object_path=rel if entry is not None else None))
        if entry is not None and str(entry.get("sha256")) in ea.LEGACY_UNPROVENANCED_VALIDATION_LOGS and rows[-1]["status"] != "canonical-validation-log-v2":
            rows[-1]["status"] = "legacy-validation-log-exempt-by-digest"
            rows[-1]["format_findings"] = []
    return sorted(rows, key=lambda row: row["path"])


def hosted_validation_log_rows(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for entry in manifest["objects"]:
        if entry.get("kind") != ea.HOSTED_VALIDATION_LOG:
            continue
        validation = entry.get("validation_log") or {}
        provenance = validation.get("provenance") or {}
        portable = {key: str(provenance[key]) for key in vlog.PORTABLE_EXECUTION_FIELDS if key in provenance}
        machine_local = {key: str(provenance[key]) for key in vlog.MACHINE_LOCAL_PROVENANCE_FIELDS if key in provenance}
        rows.append(
            {
                "origin": "hosted-validation-log-artifact",
                "run": (entry.get("run") or {}).get("id"),
                "head_sha": (entry.get("run") or {}).get("head_sha"),
                "object": entry.get("object"),
                "zip_sha256": entry.get("sha256"),
                "member": validation.get("member"),
                "member_sha256": validation.get("sha256"),
                "status": "canonical-validation-log-v2-in-served-zip",
                "portable_execution_key": portable,
                "machine_local_provenance": machine_local,
                "successor_reference": portable_successor(str(entry.get("object")), str(entry.get("sha256"))),
            }
        )
    return sorted(rows, key=lambda row: int(row["run"] or 0))


def _coverage_rows(root: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    waves = sorted({int(e["wave"]) for e in manifest["objects"] if e.get("kind") == ea.REPORT})
    newest = max(waves) if waves else None
    for wave in waves:
        for row in ea.citation_coverage(root, manifest, wave):
            row = dict(row)
            row["enforcement_scope"] = "newest-archived-wave" if wave == newest else "historical-disclosure"
            rows.append(row)
    return rows


def build(root: Path) -> dict[str, Any]:
    manifest = ea.load_manifest(root)
    coverage = _coverage_rows(root, manifest)
    successors = citation_successor_rows(manifest)
    tracked = tracked_validation_log_rows(root, manifest)
    hosted = hosted_validation_log_rows(manifest)
    cascade = ea.validation_log_cascade_plan(root, manifest)
    newest_wave = max((int(e["wave"]) for e in manifest["objects"] if e.get("kind") == ea.REPORT), default=None)

    findings: list[str] = []
    for row in coverage:
        if row["enforcement_scope"] == "newest-archived-wave" and row["state"] == "neither":
            findings.append(f"newest archived wave {row['wave']} cites `{row['cited_as']}`, neither held nor declared not held")
    for row in cascade:
        if row["state"] == "artifact-listed-not-archived":
            artifact = row.get("listed_artifact") or {}
            findings.append(f"run {row['run']} lists validation-log artifact {artifact.get('id')} but no served zip is archived")
        elif row["state"] == "validation-artifact-name-does-not-match-run-head":
            findings.append(f"run {row['run']} has a validation-log artifact whose name does not match its head")
    data = {
        "schema": SCHEMA,
        "policy": {
            "machine_local_provenance_fields": list(vlog.MACHINE_LOCAL_PROVENANCE_FIELDS),
            "portable_execution_fields": list(vlog.PORTABLE_EXECUTION_FIELDS),
            "successor_reference_form": "docs/archive/objects/<sha256><suffix> (sha256:<digest>)",
            "historical_evidence": "historical report bytes, unresolved citations and not-held declarations are preserved, never edited into successor evidence",
            "newest_archived_wave": newest_wave,
        },
        "summary": {
            "citation_coverage": {
                "held": sum(1 for row in coverage if row["state"] == "held"),
                "declared_not_held": sum(1 for row in coverage if row["state"] == "declared not held"),
                "neither": sum(1 for row in coverage if row["state"] == "neither"),
                "newest_wave_neither": sum(1 for row in coverage if row["enforcement_scope"] == "newest-archived-wave" and row["state"] == "neither"),
            },
            "explicit_citations": {
                "archived": sum(1 for row in successors if row["state"] == "archived"),
                "declared_not_held": sum(1 for row in successors if row["state"] == "declared-not-held"),
                "machine_local_absolute": sum(1 for row in successors if row["path_class"] == "machine-local-absolute"),
            },
            "validation_logs": {
                "tracked_or_archive": len(tracked),
                "canonical": sum(1 for row in tracked if row["status"] == "canonical-validation-log-v2"),
                "legacy_exempt": sum(1 for row in tracked if row["status"] == "legacy-validation-log-exempt-by-digest"),
                "hosted_artifacts": len(hosted),
            },
            "hosted_cascade": {
                "archived": sum(1 for row in cascade if row["state"] == "archived"),
                "archived_artifact_without_run_observation": len({str(row["run"]) for row in hosted} - {str(row["run"]) for row in cascade if row["state"] == "archived"}),
                "artifact_listed_not_archived": sum(1 for row in cascade if row["state"] == "artifact-listed-not-archived"),
                "artifact_rejected_not_validation_evidence": sum(1 for row in cascade if row["state"] == "artifact-rejected-not-validation-evidence"),
                "no_validation_log_artifact_in_observation": sum(1 for row in cascade if row["state"] == "no-validation-log-artifact-in-observation"),
            },
            "blocking_findings": len(findings),
        },
        "blocking_findings": findings,
        "citation_coverage": coverage,
        "citation_successors": successors,
        "validation_logs": tracked,
        "hosted_validation_logs": hosted,
        "hosted_validation_log_cascade": cascade,
    }
    return data


def _cell(value: Any) -> str:
    if value is None:
        return "—"
    return str(value).replace("|", "\\|")


def render_md(data: dict[str, Any]) -> str:
    summary = data["summary"]
    lines = [
        "# Evidence-path portability and validation-log cascade",
        "",
        "Generated by `scripts/evidence_path_portability.py` from committed evidence; do not edit by hand.",
        "Historical report bytes are not rewritten. A machine-local path below is the report's historical spelling;",
        "the successor reference is the portable content-addressed object later evidence must cite when the file was archived.",
        "When no object exists, the row remains an unresolved or declared-absent historical citation rather than invented evidence.",
        "",
        "## Summary",
        "",
        "| Measure | Count |",
        "|---|---:|",
        f"| scratch citations held | {summary['citation_coverage']['held']} |",
        f"| scratch citations declared not held | {summary['citation_coverage']['declared_not_held']} |",
        f"| historical scratch citations neither held nor declared | {summary['citation_coverage']['neither']} |",
        f"| newest-wave scratch citations neither held nor declared | {summary['citation_coverage']['newest_wave_neither']} |",
        f"| explicit citations with archived successors | {summary['explicit_citations']['archived']} |",
        f"| explicit machine-local absolute citations | {summary['explicit_citations']['machine_local_absolute']} |",
        f"| tracked/archive validation logs | {summary['validation_logs']['tracked_or_archive']} |",
        f"| hosted validation-log artifacts held | {summary['validation_logs']['hosted_artifacts']} |",
        f"| held artifacts whose run observation is not archived yet | {summary['hosted_cascade']['archived_artifact_without_run_observation']} |",
        f"| listed validation-log artifacts not yet archived | {summary['hosted_cascade']['artifact_listed_not_archived']} |",
        f"| served validation-log artifacts rejected as malformed | {summary['hosted_cascade']['artifact_rejected_not_validation_evidence']} |",
        f"| blocking findings | {summary['blocking_findings']} |",
        "",
        "## Portable validation-log provenance",
        "",
        "The byte identity of a log is always its SHA-256. The portable execution comparison key contains only",
        "`head`, `python`, `worktree`, `command` and `rc`; `python_executable` and `cwd` remain evidence of the",
        "producing machine but are never portable references. Equal comparison keys are not proof of equal validation:",
        "timestamps and the full byte stream still matter.",
        "",
        "## Machine-local or checkout-local explicit citations and their successors",
        "",
        "| Wave | Role | Historical spelling | State | Portable successor reference |",
        "|---:|---|---|---|---|",
    ]
    interesting = [row for row in data["citation_successors"] if row["path_class"] in {"machine-local-absolute", "checkout-local-git"}]
    for row in sorted(interesting, key=lambda row: (str(row.get("wave")), str(row.get("role")), row["cited_as"])):
        lines.append(f"| {_cell(row.get('wave'))} | {_cell(str(row.get('role')).replace('-', ' '))} | `{_cell(row['cited_as'])}` | {_cell(row['state'])} | {_cell(row.get('successor_reference'))} |")
    if not interesting:
        lines.append("| — | — | — | — | — |")
    lines += [
        "",
        "## Hosted validation-log artifact cascade",
        "",
        "| Run | Head | State | Artifact | Archived object |",
        "|---:|---|---|---|---|",
    ]
    for row in data["hosted_validation_log_cascade"]:
        if row["state"] == "no-validation-log-artifact-in-observation":
            continue
        artifact = row.get("listed_artifact") or {}
        lines.append(f"| {row['run']} | `{_cell(str(row.get('head_sha') or '')[:12])}` | {_cell(row['state'])} | {_cell(artifact.get('name'))} | {_cell(row.get('object'))} |")
    lines += [
        "",
        "## Blocking findings",
        "",
    ]
    if data["blocking_findings"]:
        lines += [f"- {finding}" for finding in data["blocking_findings"]]
    else:
        lines.append("None.")
    lines += [
        "",
        "The complete machine-readable rows are in `cascade.json` beside this page.",
        "",
    ]
    return "\n".join(lines)


def write(root: Path) -> None:
    data = build(root)
    for path, text in ((OUT_JSON, _dump(data)), (OUT_MD, render_md(data))):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def check(root: Path) -> list[str]:
    data = build(root)
    expected = {OUT_JSON: _dump(data), OUT_MD: render_md(data)}
    findings: list[str] = []
    for path, text in expected.items():
        target = root / path
        if not target.is_file():
            findings.append(f"{path} is missing; run `python3 scripts/evidence_path_portability.py --write`")
        elif target.read_text() != text:
            findings.append(f"{path} is not the current portability rendering; run `python3 scripts/evidence_path_portability.py --write`")
    findings += data["blocking_findings"]
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        write(root)
        print(f"evidence-path-portability: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    findings = check(root)
    if findings:
        for finding in findings:
            print(f"check-evidence-path-portability: {finding}", file=sys.stderr)
        print(f"check-evidence-path-portability: REFUSING, {len(findings)} finding(s).", file=sys.stderr)
        return 1
    print("check-evidence-path-portability: portable successor references and validation-log cascade are current; no blocking gap")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
