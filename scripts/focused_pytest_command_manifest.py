"""Machine-generated executable manifests for focused pytest claims.

Wave-24 verifier finding N1 was narrow but real: report prose named focused-batch surfaces
and pass totals without pinning an executable selection. This module turns a small, explicit
input into a deterministic manifest whose commands can be copied and run. It deliberately
separates three things:

- the exact canonical command generated now;
- the historical report observation, when an authoritative source records one;
- historical totals that cannot be reconstructed because their exact selections were never
  recorded.

The canonical commands use `python3.11` because that is the repository's declared test
interpreter line. The manifest does not claim that every machine happens to have that name
on PATH; environment provisioning is a separate fact and is never success evidence.

    python3 scripts/focused_pytest_command_manifest.py --write
    python3 scripts/focused_pytest_command_manifest.py --check
    python3 scripts/focused_pytest_command_manifest.py --print-command ID
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
INPUT = "docs/observations/focused-pytest-commands/batches.input.json"
OUT_JSON = "docs/observations/focused-pytest-commands/manifest.json"
OUT_MD = "docs/observations/focused-pytest-commands/manifest.md"
INPUT_SCHEMA = "vernier.focused-pytest-command-batches-input/2"
SCHEMA = "vernier.focused-pytest-command-manifest/2"
W24_VERIFIER_SHA256 = "f76c3f85bcaf88a2e8447dd3b86e506b0fa911e5e9f04429c3fb37a08e2a79d6"
W24_VERIFIER_BYTES = 25552
W26_EXACT_AFFECTED_SURFACE_FILES = (
    "tests/test_ci_observations.py",
    "tests/test_close_automation.py",
    "tests/test_close_chain.py",
    "tests/test_close_integration_checklist.py",
    "tests/test_close_verifier_adversarial_audit.py",
    "tests/test_dinov2_spread_rootcause.py",
    "tests/test_focused_pytest_command_manifest.py",
    "tests/test_heavyweight_environment_contract.py",
    "tests/test_history_waiver_followup.py",
    "tests/test_replay_scope_provenance.py",
    "tests/test_runbook_closeorder_conditional.py",
    "tests/test_snapshot_claims.py",
    "tests/test_w23_verifier_integration_audit.py",
    "tests/test_w25_verifier_integration_audit.py",
    "tests/test_wave25run_48050750295_harvest.py",
    "tests/test_dinov2_tolerances.py",
    "tests/test_dinov2_owner_decision.py",
    "tests/test_owner_decision_dossier.py",
    "tests/test_owner_publication_cascade.py",
    "tests/test_ci_held_owner_packet.py",
    "tests/test_export_space_data.py",
    "tests/test_postdelete_execution_readiness.py",
    "tests/test_heldrun_rehearsal_execution_readiness.py",
    "tests/test_w24_verifier_integration_audit.py",
)


REQUIRED_BATCH_IDS = {
    "w24-independent-verifier-repair-boundary",
    "w25-focused-pytest-command-manifest",
    "w25-clone-mirror-provenance",
    "w25-mirror-ref-repair",
    "w25-w23-verifier-integration-audit",
    "w25-verifier-changed-test-surface-forward",
    "w25-integration-composed-410-forward",
    "w26-verifier-exact-affected-surface",
}


class ManifestError(RuntimeError):
    """The manifest input or committed output is absent, malformed or stale."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ManifestError(f"{path} is missing")
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"{path} is not readable JSON: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ManifestError(f"{path} is not a JSON object")
    return loaded


def load_input(root: Path) -> dict[str, Any]:
    return _load_json(root / INPUT)


def _valid_test_file(rel: str) -> bool:
    return rel.startswith("tests/test_") and rel.endswith(".py") and ".." not in Path(rel).parts


def _static_test_count(path: Path) -> int:
    """A pytest-shaped static count: top-level test functions plus methods in Test classes.

    This is deliberately labelled static. Parametrization can make pytest's collected-item
    count larger, and import-time skips can make the executed count smaller. The known wave-24
    batch has neither complication, but the manifest does not use static counting as a substitute
    for a recorded execution result.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    count = 0
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            count += 1
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            count += sum(
                isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test_")
                for child in node.body
            )
    return count


def input_problems(found: dict[str, Any]) -> list[str]:
    """Attacks and malformed input shapes the generator refuses."""
    problems: list[str] = []
    if found.get("schema") != INPUT_SCHEMA:
        problems.append(f"schema is not {INPUT_SCHEMA}")

    sources = found.get("source_documents")
    if not isinstance(sources, dict):
        problems.append("source_documents is not an object")
        sources = {}
    verifier = sources.get("w24-independent-verifier")
    if not isinstance(verifier, dict):
        problems.append("source_documents.w24-independent-verifier is missing")
    else:
        if verifier.get("sha256") != W24_VERIFIER_SHA256:
            problems.append("the wave-24 verifier source digest is not the pinned report digest")
        if verifier.get("bytes") != W24_VERIFIER_BYTES:
            problems.append("the wave-24 verifier source byte count is not the pinned byte count")

    batches = found.get("batches")
    if not isinstance(batches, list) or not batches:
        problems.append("batches is not a nonempty list")
        batches = []
    ids = [row.get("id") for row in batches if isinstance(row, dict)]
    if len(ids) != len(set(ids)):
        problems.append("batch ids are not unique")
    if not REQUIRED_BATCH_IDS.issubset(set(ids)):
        problems.append(f"batch ids do not include the required set {sorted(REQUIRED_BATCH_IDS)}")

    for row in batches:
        if not isinstance(row, dict):
            problems.append("a batch row is not an object")
            continue
        batch_id = str(row.get("id"))
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", batch_id):
            problems.append(f"batch id {batch_id!r} is not a stable lowercase id")
        if row.get("interpreter") != "python3.11":
            problems.append(f"{batch_id}: interpreter is not python3.11")
        files = row.get("test_files")
        if not isinstance(files, list) or not files or any(not isinstance(rel, str) or not _valid_test_file(rel) for rel in files):
            problems.append(f"{batch_id}: test_files is not a nonempty tests/test_*.py list")
            files = []
        if len(files) != len(set(files)):
            problems.append(f"{batch_id}: test_files contains a duplicate")
        args = row.get("pytest_args")
        if not isinstance(args, list) or any(not isinstance(arg, str) or not arg for arg in args):
            problems.append(f"{batch_id}: pytest_args is not a list of nonempty strings")
        if row.get("evidence_source") not in sources:
            problems.append(f"{batch_id}: evidence_source does not name a pinned source document")
        if not isinstance(row.get("purpose"), str) or len(str(row.get("purpose"))) < 20:
            problems.append(f"{batch_id}: purpose is absent or too vague")
        selection_provenance = row.get("selection_provenance")
        if selection_provenance is not None:
            if not isinstance(selection_provenance, str) or "not the historical" not in selection_provenance or "no historical" not in selection_provenance:
                problems.append(f"{batch_id}: selection_provenance does not refuse historical-invocation and historical-result overclaims")
        elif batch_id in {"w25-verifier-changed-test-surface-forward", "w25-integration-composed-410-forward"}:
            problems.append(f"{batch_id}: forward reconstruction lacks explicit selection provenance")
        result = row.get("result_observation")
        if result is not None:
            if not isinstance(result, dict):
                problems.append(f"{batch_id}: result_observation is not an object or null")
            else:
                if result.get("source") != row.get("evidence_source"):
                    problems.append(f"{batch_id}: result observation is not attributed to the batch evidence source")
                status = result.get("status")
                if status not in {"passed", "failed"}:
                    problems.append(f"{batch_id}: only authoritative passed or failed observations are represented here")
                if not isinstance(result.get("passed"), int) or int(result.get("passed", -1)) < 0:
                    problems.append(f"{batch_id}: passed observation is not a nonnegative integer")
                if not isinstance(result.get("failed"), int) or int(result.get("failed", -1)) < 0:
                    problems.append(f"{batch_id}: failed observation is not a nonnegative integer")
                if status == "passed" and result.get("failed") != 0:
                    problems.append(f"{batch_id}: a passed observation has nonzero failures")
                if status == "passed" and int(result.get("passed", 0)) < 1:
                    problems.append(f"{batch_id}: a passed observation has no passes")
                if status == "failed" and int(result.get("failed", 0)) < 1:
                    problems.append(f"{batch_id}: a failed observation has no failures")

    w26 = next((row for row in batches if isinstance(row, dict) and row.get("id") == "w26-verifier-exact-affected-surface"), None)
    if w26 is not None:
        if tuple(w26.get("test_files") or ()) != W26_EXACT_AFFECTED_SURFACE_FILES:
            problems.append("w26-verifier-exact-affected-surface: test files are not the exact verifier-recovered 24-file composition")
        result = w26.get("result_observation") or {}
        if (result.get("status"), result.get("collected"), result.get("passed"), result.get("failed")) != ("failed", 574, 551, 23):
            problems.append("w26-verifier-exact-affected-surface: result is not the authoritative red 574/551/23 observation")
        if result.get("observed_tree") != "408fc4f6f8317791549c630a36b35492d2ce1251" or result.get("not_byte_provenance_for_current_files") is not True:
            problems.append("w26-verifier-exact-affected-surface: result does not carry its audited-head byte-provenance boundary")

    historical = found.get("unreconstructed_historical_claims")
    if not isinstance(historical, list):
        problems.append("unreconstructed_historical_claims is missing")
    else:
        raw_totals: list[int] = []
        for row in historical:
            if isinstance(row, dict) and isinstance(row.get("claimed_passed"), int):
                raw_totals.append(int(row["claimed_passed"]))
            elif isinstance(row, dict):
                problems.append("an unreconstructed historical row has no integer claimed_passed total")
        totals = sorted(raw_totals)
        if totals != [157, 298, 410]:
            problems.append("the unreconstructed historical totals are not the verifier-audited 157, 298 and 410")
        for row in historical:
            if not isinstance(row, dict) or "exact test selection" not in str(row.get("reason")):
                problems.append("an unreconstructed historical row does not name the missing exact test selection")
    return sorted(set(problems))


def _file_rows(root: Path, files: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rel in files:
        path = root / rel
        if not path.is_file():
            raise ManifestError(f"{rel} named by {INPUT} does not exist")
        data = path.read_bytes()
        rows.append({
            "path": rel,
            "sha256": _sha256(data),
            "bytes": len(data),
            "static_test_function_count": _static_test_count(path),
        })
    return rows


def build(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    if problems:
        raise ManifestError("; ".join(problems))
    batches: list[dict[str, Any]] = []
    for row in found["batches"]:
        file_rows = _file_rows(root, list(row["test_files"]))
        argv = [row["interpreter"], "-m", "pytest", *row["pytest_args"], *row["test_files"]]
        static_count = sum(item["static_test_function_count"] for item in file_rows)
        result = row.get("result_observation")
        result_out = None
        if result is not None:
            result_out = {
                **result,
                "passed_equals_static_test_function_count": result["passed"] == static_count,
                "command_provenance": "the file selection is explicit in the authoritative report; the argv is a canonical reconstruction, not a claim about the verifier's literal shell line",
            }
            if result.get("status") == "failed":
                result_out["red_result_is_not_validation_green_evidence"] = True
                if isinstance(result.get("collected"), int):
                    result_out["passed_plus_failed_equals_collected"] = result["passed"] + result["failed"] == result["collected"]
        batches.append({
            "id": row["id"],
            "purpose": row["purpose"],
            "evidence_source": row["evidence_source"],
            "evidence_excerpt": row["evidence_excerpt"],
            "selection_provenance": row.get("selection_provenance"),
            "command": {
                "working_directory": "repository root",
                "argv": argv,
                "shell": shlex.join(argv),
            },
            "test_files": file_rows,
            "static_test_function_count": static_count,
            "result_observation": result_out,
            "execution_boundary": "an executable command manifest only; no pass is claimed unless result_observation names an authoritative recorded execution",
        })
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/focused_pytest_command_manifest.py --write",
        "input": {
            "path": INPUT,
            "sha256": _sha256((root / INPUT).read_bytes()),
        },
        "decides": "nothing. These are executable focused-test commands and provenance boundaries, not validation-green evidence",
        "interpreter_contract": "argv[0] is python3.11; provisioning that interpreter and dependencies is required but is never itself test-success evidence",
        "source_documents": found["source_documents"],
        "batches": batches,
        "unreconstructed_historical_claims": found["unreconstructed_historical_claims"],
        "historical_boundary": "the wave-24 integration report's 157-passed and 298-passed totals and the wave-25 integration report's 410-passed total remain non-executable historical claims because their exact selections were not recorded; forward reconstruction commands are labelled non-historical and this manifest does not invent those selections",
    }
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def render_md(record: dict[str, Any]) -> str:
    lines = [
        "# Focused pytest command manifests",
        "",
        "Generated by `python3 scripts/focused_pytest_command_manifest.py --write`; do not edit. These commands are executable focused-test selections, not broad validation and not validation-green evidence.",
        "",
        "## Canonical commands",
        "",
    ]
    for batch in record["batches"]:
        lines += [
            f"### `{batch['id']}`",
            "",
            batch["purpose"],
            "",
            "```sh",
            batch["command"]["shell"],
            "```",
            "",
            f"Working directory: {batch['command']['working_directory']}. Static test-function count in the pinned files: {batch['static_test_function_count']}.",
        ]
        if batch.get("selection_provenance"):
            lines += ["", f"Selection provenance: {batch['selection_provenance']}."]
        result = batch["result_observation"]
        if result is None:
            lines.append("No execution result is recorded in this manifest for this batch; running the command is still required before any pass claim.")
        elif result.get("status") == "failed":
            lines.append(
                f"Recorded red observation: {result['passed']} passed, {result['failed']} failed, attributed to `{result['source']}`. "
                "The file selection is authoritative; the argv is a canonical reconstruction, not a claim about the verifier's literal shell line. "
                "This red result is evidence of the named debt, not validation-green evidence."
                + (" The observation belongs to the tree named in the result and is not byte-provenance for the current files."
                   if result.get("not_byte_provenance_for_current_files") else "")
            )
        else:
            lines.append(
                f"Recorded observation: {result['passed']} passed, {result['failed']} failed, attributed to `{result['source']}`. "
                "The file selection is authoritative; the argv is a canonical reconstruction, not a claim about the verifier's literal shell line."
            )
        lines += ["", "Files:", ""]
        lines.extend(f"- `{row['path']}` (`{row['static_test_function_count']}` static test functions, sha256 `{row['sha256']}`)" for row in batch["test_files"])
        lines.append("")
    lines += [
        "## Historical claims deliberately not reconstructed",
        "",
    ]
    for row in record["unreconstructed_historical_claims"]:
        lines.append(f"- {row['source']}: {row['claimed_passed']} passed is not executable here because {row['reason']}")
    lines += [
        "",
        "## Boundary",
        "",
        "`python3.11` must resolve to the declared Python 3.11 test environment. Provisioning that environment is necessary to execute a command but is never itself evidence that tests passed. These focused commands are not the full test suite, hosted validation, a rehearsal, or close evidence.",
        "",
    ]
    return "\n".join(lines)


def write(root: Path) -> None:
    first = build(root)
    second = build(root)
    if render_json(first) != render_json(second) or render_md(first) != render_md(second):
        raise ManifestError("two consecutive manifest builds differ; not a fixed point")
    for rel, text in ((OUT_JSON, render_json(first)), (OUT_MD, render_md(first))):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def check(root: Path) -> list[str]:
    try:
        record = build(root)
    except ManifestError as exc:
        return [str(exc)]
    problems: list[str] = []
    for rel, text in ((OUT_JSON, render_json(record)), (OUT_MD, render_md(record))):
        path = root / rel
        if not path.exists():
            problems.append(f"{rel} is missing")
        elif path.read_text(encoding="utf-8") != text:
            problems.append(f"{rel} is not what the generator writes")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--print-command", metavar="ID")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        try:
            write(root)
        except ManifestError as exc:
            print(f"focused-pytest-command-manifest: REFUSING: {exc}", file=sys.stderr)
            return 1
        print(f"focused-pytest-command-manifest: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    if args.print_command:
        try:
            record = build(root)
        except ManifestError as exc:
            print(f"focused-pytest-command-manifest: REFUSING: {exc}", file=sys.stderr)
            return 1
        for batch in record["batches"]:
            if batch["id"] == args.print_command:
                print(batch["command"]["shell"])
                return 0
        print(f"focused-pytest-command-manifest: no batch id {args.print_command!r}", file=sys.stderr)
        return 2
    problems = check(root)
    for problem in problems:
        print(f"focused-pytest-command-manifest: {problem}")
    if not problems:
        print("focused-pytest-command-manifest: current")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
