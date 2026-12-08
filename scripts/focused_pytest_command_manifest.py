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
import subprocess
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
W25_VERIFIER_SHA256 = "01d057edefdfe2d92dd39539ea9378a88ad85e0552e322b991a3919beb6e6c71"
W25_VERIFIER_BYTES = 21351
CHANGED_TEST_SURFACE_RULE = "git diff --name-only BASE HEAD -- tests/test_*.py"
INTEGRATION_COMPOSED_RECONSTRUCTION_ID = "integration-composed-w25-changed-test-surface-reconstruction"
REQUIRED_BATCH_IDS = {
    "w24-independent-verifier-repair-boundary",
    "w25-focused-pytest-command-manifest",
    "w25-clone-mirror-provenance",
    "w25-mirror-ref-repair",
    "w25-w23-verifier-integration-audit",
    INTEGRATION_COMPOSED_RECONSTRUCTION_ID,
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


def _composition_input_problems(batch_id: str, row: dict[str, Any]) -> list[str]:
    """Shape requirements for a mechanically derived integration-composed batch input."""
    problems: list[str] = []
    composition = row.get("integration_composition")
    if batch_id.startswith("integration-composed-") and composition is None:
        return [f"{batch_id}: integration-composed batches must declare integration_composition"]
    if composition is None:
        return []
    if not isinstance(composition, dict):
        return [f"{batch_id}: integration_composition is not an object"]
    if composition.get("type") != "changed-test-surface":
        problems.append(f"{batch_id}: integration_composition.type is not changed-test-surface")
    for key in ("base_commit", "head_commit"):
        value = composition.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
            problems.append(f"{batch_id}: integration_composition.{key} is not a full lowercase commit hash")
    if composition.get("selection_rule") != CHANGED_TEST_SURFACE_RULE:
        problems.append(f"{batch_id}: integration_composition.selection_rule is not the pinned changed-test-surface rule")
    boundary = str(composition.get("provenance_boundary"))
    if "not the integration's unrecorded historical invocation" not in boundary:
        problems.append(f"{batch_id}: integration_composition provenance does not refuse the unrecorded historical invocation")
    return problems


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
    verifier25 = sources.get("w25-independent-verifier")
    if not isinstance(verifier25, dict):
        problems.append("source_documents.w25-independent-verifier is missing")
    else:
        if verifier25.get("sha256") != W25_VERIFIER_SHA256:
            problems.append("the wave-25 verifier source digest is not the pinned report digest")
        if verifier25.get("bytes") != W25_VERIFIER_BYTES:
            problems.append("the wave-25 verifier source byte count is not the pinned byte count")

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
        result = row.get("result_observation")
        if result is not None:
            if not isinstance(result, dict):
                problems.append(f"{batch_id}: result_observation is not an object or null")
            else:
                if result.get("source") != row.get("evidence_source"):
                    problems.append(f"{batch_id}: result observation is not attributed to the batch evidence source")
                if result.get("status") != "passed":
                    problems.append(f"{batch_id}: only an authoritative passed observation is represented here")
                if not isinstance(result.get("passed"), int) or int(result.get("passed", -1)) < 1:
                    problems.append(f"{batch_id}: passed observation is not a positive integer")
                if result.get("failed") != 0:
                    problems.append(f"{batch_id}: failed observation is not zero")
        problems.extend(_composition_input_problems(batch_id, row))

    integration_historical = found.get("unreconstructed_integration_composed_claims")
    if not isinstance(integration_historical, list):
        problems.append("unreconstructed_integration_composed_claims is missing")
    else:
        integration_totals: list[int] = []
        for row in integration_historical:
            if isinstance(row, dict) and isinstance(row.get("claimed_passed"), int):
                integration_totals.append(int(row["claimed_passed"]))
        if sorted(integration_totals) != [410]:
            problems.append("the unreconstructed integration-composed totals are not the verifier's 410")
        for row in integration_historical:
            reason = str(row.get("reason")) if isinstance(row, dict) else ""
            if "exact test selection" not in reason or "invent evidence" not in reason:
                problems.append("an unreconstructed integration-composed row does not name the missing exact test selection and invention refusal")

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
        if totals != [157, 298]:
            problems.append("the unreconstructed historical totals are not the verifier's 157 and 298")
        for row in historical:
            if not isinstance(row, dict) or "exact test selection" not in str(row.get("reason")):
                problems.append("an unreconstructed historical row does not name the missing exact test selection")
    return sorted(set(problems))


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)


def _composition_record(root: Path, batch_id: str, row: dict[str, Any]) -> dict[str, Any] | None:
    """Verify an integration-composed selection against git, never from memory."""
    composition = row.get("integration_composition")
    if composition is None:
        return None
    base = str(composition["base_commit"])
    head = str(composition["head_commit"])
    ancestry = _git(root, "merge-base", "--is-ancestor", base, head)
    if ancestry.returncode != 0:
        raise ManifestError(f"{batch_id}: composed base {base} is not an ancestor of head {head} in this clone")
    diff = _git(root, "diff", "--name-only", base, head, "--", "tests/test_*.py")
    if diff.returncode != 0:
        detail = (diff.stderr or diff.stdout).strip()
        raise ManifestError(f"{batch_id}: cannot recompute the composed changed-test surface: {detail}")
    derived = [line for line in diff.stdout.splitlines() if line]
    declared = list(row["test_files"])
    if derived != declared:
        raise ManifestError(f"{batch_id}: declared files do not equal the pinned git changed-test surface")
    drifted: list[str] = []
    for rel in declared:
        blob = _git(root, "show", f"{head}:{rel}")
        if blob.returncode != 0:
            raise ManifestError(f"{batch_id}: cannot read {rel} at composed head {head}")
        if blob.stdout.encode("utf-8") != (root / rel).read_bytes():
            drifted.append(rel)
    if drifted:
        raise ManifestError(f"{batch_id}: recorded composed-batch file bytes drifted at {', '.join(drifted)}; refusing to recycle the observation")
    return {
        **composition,
        "selection_verified_against_git_diff": True,
        "changed_test_file_count": len(declared),
        "current_files_match_composed_head_bytes": True,
        "observation_byte_boundary": "the recorded observation is carried only while every selected test file is byte-identical to the pinned composed head",
    }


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
        composition = _composition_record(root, str(row["id"]), row)
        file_rows = _file_rows(root, list(row["test_files"]))
        argv = [row["interpreter"], "-m", "pytest", *row["pytest_args"], *row["test_files"]]
        static_count = sum(item["static_test_function_count"] for item in file_rows)
        result = row.get("result_observation")
        result_out = None
        if result is not None:
            command_provenance = "the file selection is explicit in the authoritative report; the argv is a canonical reconstruction, not a claim about the verifier's literal shell line"
            if composition is not None:
                command_provenance = (
                    "the composition criterion is explicit in the authoritative report and the exact file list and bytes are mechanically verified against git; "
                    "the argv is a canonical reconstruction, not a claim about the verifier's literal shell line, and not the integration's unrecorded historical 410-test invocation"
                )
            result_out = {
                **result,
                "passed_equals_static_test_function_count": result["passed"] == static_count,
                "command_provenance": command_provenance,
            }
        batch = {
            "id": row["id"],
            "purpose": row["purpose"],
            "evidence_source": row["evidence_source"],
            "evidence_excerpt": row["evidence_excerpt"],
            "command": {
                "working_directory": "repository root",
                "argv": argv,
                "shell": shlex.join(argv),
            },
            "test_files": file_rows,
            "static_test_function_count": static_count,
            "result_observation": result_out,
            "execution_boundary": "an executable command manifest only; no pass is claimed unless result_observation names an authoritative recorded execution",
        }
        if composition is not None:
            batch["integration_composition"] = composition
        batches.append(batch)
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
        "unreconstructed_integration_composed_claims": found["unreconstructed_integration_composed_claims"],
        "historical_boundary": "the wave-24 integration report's 157-passed and 298-passed totals and the wave-25 integration entry's 410-passed composed total remain non-executable historical claims because their exact selections were not recorded; this manifest does not invent those selections",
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
        ]
        composition = batch.get("integration_composition")
        if composition is not None:
            lines += [
                f"Integration-composed selection `{composition['base_commit']}..{composition['head_commit']}` using `{composition['selection_rule']}`; {composition['changed_test_file_count']} files are mechanically verified and byte-identical to the composed head.",
                "",
                "This pins the independent verifier's reconstruction surface only. It is not the integration's unrecorded historical 410-test invocation and does not make that historical total executable.",
                "",
            ]
        lines += [
            "```sh",
            batch["command"]["shell"],
            "```",
            "",
            f"Working directory: {batch['command']['working_directory']}. Static test-function count in the pinned files: {batch['static_test_function_count']}.",
        ]
        result = batch["result_observation"]
        if result is None:
            lines.append("No execution result is recorded in this manifest for this batch; running the command is still required before any pass claim.")
        else:
            provenance_sentence = "The file selection is authoritative; the argv is a canonical reconstruction, not a claim about the verifier's literal shell line."
            if composition is not None:
                provenance_sentence = (
                    "The selection criterion is authoritative and the exact files are mechanically verified; the argv is a canonical reconstruction, "
                    "not the verifier's literal shell line and not the integration's unrecorded historical 410-test invocation."
                )
            lines.append(
                f"Recorded observation: {result['passed']} passed, {result['failed']} failed, attributed to `{result['source']}`. "
                + provenance_sentence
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
    for row in record["unreconstructed_integration_composed_claims"]:
        lines.append(f"- {row['source']}: integration-composed claim of {row['claimed_passed']} passed is not executable here because {row['reason']}")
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
