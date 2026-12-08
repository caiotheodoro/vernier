"""Machine-generated executable manifests for focused pytest claims.

Wave-24 verifier finding N1 was narrow but real: report prose named focused-batch surfaces
and pass totals without pinning an executable selection. This module turns a small, explicit
input into a deterministic manifest whose commands can be copied and run. It deliberately
separates three things:

- the exact canonical command generated now;
- the historical report observation, when an authoritative source records one;
- whether the selection was pinned before execution or is only post-hoc recovered composition;
- historical totals and invocations that cannot be reconstructed because their exact selections
  or literal commands were never recorded.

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
INPUT_SCHEMA = "vernier.focused-pytest-command-batches-input/3"
SCHEMA = "vernier.focused-pytest-command-manifest/3"
W24_VERIFIER_SHA256 = "f76c3f85bcaf88a2e8447dd3b86e506b0fa911e5e9f04429c3fb37a08e2a79d6"
W24_VERIFIER_BYTES = 25552
W26_VERIFIER_SHA256 = "0b837773674660d1bf1c59769201b6ed1dc12caeb7cdd99d41f6d418513321a8"
W26_VERIFIER_BYTES = 25679
W26_INVOCATION_RESIDUE_LINE_SHA256 = "9e56f121777189744dd0947ebb0158a0ed65fe847c87bb005d5142c5df182bae"
W26_COMPOSITION_SHA256 = "0d0f778d2d81d8736023a338251fda7bd927944862e0e8a5be444e5828d4c53a"
W26_COMPOSITION_BYTES = 946
# These rows predate the schema-3 execution-pinning contract. They remain executable
# reconstructions or lane-local command surfaces, but no pre-execution-pinning claim is made
# for them and they must not silently become the template for a new result-bearing batch.
LEGACY_UNPINNED_PROVENANCE_IDS = {
    "w24-independent-verifier-repair-boundary",
    "w25-focused-pytest-command-manifest",
    "w25-clone-mirror-provenance",
    "w25-mirror-ref-repair",
    "w25-w23-verifier-integration-audit",
    "w25-verifier-changed-test-surface-forward",
    "w25-integration-composed-410-forward",
}
REQUIRED_BATCH_IDS = LEGACY_UNPINNED_PROVENANCE_IDS | {
    "w26-integration-affected-surface-recovered",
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
    verifier26 = sources.get("w26-independent-verifier")
    if not isinstance(verifier26, dict):
        problems.append("source_documents.w26-independent-verifier is missing")
    else:
        if verifier26.get("sha256") != W26_VERIFIER_SHA256:
            problems.append("the wave-26 verifier source digest is not the pinned report digest")
        if verifier26.get("bytes") != W26_VERIFIER_BYTES:
            problems.append("the wave-26 verifier source byte count is not the pinned byte count")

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
        pinning = row.get("execution_pinning")
        if batch_id not in LEGACY_UNPINNED_PROVENANCE_IDS and not isinstance(pinning, dict):
            problems.append(f"{batch_id}: a non-legacy batch lacks explicit execution-pinning provenance")
        if pinning is not None:
            if not isinstance(pinning, dict):
                problems.append(f"{batch_id}: execution_pinning is not an object")
            else:
                mode = pinning.get("mode")
                if mode not in {"pre-execution-pin", "post-hoc-composition-recovery"}:
                    problems.append(f"{batch_id}: execution_pinning.mode is not pre-execution-pin or post-hoc-composition-recovery")
                if mode == "post-hoc-composition-recovery" and batch_id != "w26-integration-affected-surface-recovered":
                    problems.append(f"{batch_id}: post-hoc composition recovery is reserved for the pinned wave-26 historical exception; future batches require a pre-execution pin")
                expected_pinned = mode == "pre-execution-pin"
                if pinning.get("pinned_before_execution") is not expected_pinned:
                    problems.append(f"{batch_id}: pinned_before_execution does not match execution_pinning.mode")
                if mode == "pre-execution-pin":
                    commit = pinning.get("pin_commit")
                    result_present = isinstance(row.get("result_observation"), dict)
                    if commit is not None and (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit)):
                        problems.append(f"{batch_id}: pin_commit is neither null while pending nor a full lowercase commit hash")
                    if result_present and (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit)):
                        problems.append(f"{batch_id}: a result-bearing pre-execution pin lacks the full lowercase pin_commit hash")
                elif not isinstance(pinning.get("residue_source"), str) or "volatile" not in str(pinning.get("residue_source")):
                    problems.append(f"{batch_id}: post-hoc composition recovery does not name volatile residue as its source")
                provenance = str(pinning.get("provenance") or "")
                if len(provenance) < 40 or ("not a pre-execution pin" not in provenance and mode == "post-hoc-composition-recovery"):
                    problems.append(f"{batch_id}: execution-pinning provenance is absent, vague, or does not refuse a pre-execution-pinning overclaim")

        composition = row.get("recovered_composition")
        if batch_id == "w26-integration-affected-surface-recovered":
            composition_bytes = ("\n".join(files) + "\n").encode("utf-8")
            if not isinstance(composition, dict):
                problems.append(f"{batch_id}: the historical exception lacks recovered_composition")
            else:
                if composition.get("sha256") != W26_COMPOSITION_SHA256 or composition.get("bytes") != W26_COMPOSITION_BYTES:
                    problems.append(f"{batch_id}: recovered_composition does not carry the pinned verifier-copy digest and byte count")
                if _sha256(composition_bytes) != W26_COMPOSITION_SHA256 or len(composition_bytes) != W26_COMPOSITION_BYTES:
                    problems.append(f"{batch_id}: test_files do not reproduce the pinned verifier-copy composition bytes exactly")
                if "post-hoc verifier copy" not in str(composition.get("boundary")).lower() or "volatile composition" not in str(composition.get("boundary")).lower():
                    problems.append(f"{batch_id}: recovered_composition boundary does not name the post-hoc volatile composition provenance")
        elif composition is not None:
            problems.append(f"{batch_id}: recovered_composition is reserved for the pinned wave-26 historical exception")

        residue = row.get("observed_invocation_residue")
        if batch_id == "w26-integration-affected-surface-recovered":
            if not isinstance(residue, dict):
                problems.append(f"{batch_id}: the historical exception lacks observed_invocation_residue")
            else:
                residue_line = residue.get("residue_line")
                if not isinstance(residue_line, str) or _sha256((residue_line + "\n").encode("utf-8")) != W26_INVOCATION_RESIDUE_LINE_SHA256:
                    problems.append(f"{batch_id}: residue_line is not the digest-pinned surviving process-display line")
                if residue.get("residue_line_sha256") != W26_INVOCATION_RESIDUE_LINE_SHA256:
                    problems.append(f"{batch_id}: residue_line_sha256 is not the pinned digest")
                if residue.get("source_line") != 21:
                    problems.append(f"{batch_id}: source_line is not the pinned process-display line number")
                command = residue.get("extracted_bash_command")
                if not isinstance(command, str) or not isinstance(residue_line, str) or not residue_line.endswith("bash -c " + command):
                    problems.append(f"{batch_id}: extracted_bash_command is not exactly the bash-c suffix of the pinned residue line")
                invocation = residue.get("pytest_invocation")
                extra_files = " ".join(files[15:])
                if not isinstance(invocation, str) or not invocation.startswith("python3 -m pytest -q -p no:cacheprovider $(cat /tmp/changedtests) ") or extra_files not in invocation:
                    problems.append(f"{batch_id}: pytest_invocation is not the pinned residual pytest shape or does not carry the nine extra files")
                boundary = str(residue.get("boundary") or "")
                if "volatile process-display residue" not in boundary.lower() or "not a pre-execution pin" not in boundary:
                    problems.append(f"{batch_id}: invocation residue boundary does not refuse pre-execution provenance overclaims")
        elif residue is not None:
            problems.append(f"{batch_id}: observed_invocation_residue is reserved for the pinned wave-26 historical exception")

        result = row.get("result_observation")
        if batch_id in LEGACY_UNPINNED_PROVENANCE_IDS and batch_id != "w24-independent-verifier-repair-boundary" and result is not None:
            problems.append(f"{batch_id}: a legacy command row cannot acquire a new result observation; create a new pre-execution-pinned batch id instead")
        if result is not None:
            if not isinstance(result, dict):
                problems.append(f"{batch_id}: result_observation is not an object or null")
            else:
                if result.get("source") != row.get("evidence_source"):
                    problems.append(f"{batch_id}: result observation is not attributed to the batch evidence source")
                if batch_id not in LEGACY_UNPINNED_PROVENANCE_IDS:
                    result_head = result.get("head_sha")
                    if not isinstance(result_head, str) or not re.fullmatch(r"[0-9a-f]{40}", result_head):
                        problems.append(f"{batch_id}: a non-legacy result observation lacks the full lowercase head_sha at which it was observed")
                if result.get("status") not in {"passed", "failed"}:
                    problems.append(f"{batch_id}: result status is not passed or failed")
                if not isinstance(result.get("passed"), int) or int(result.get("passed", -1)) < 1:
                    problems.append(f"{batch_id}: passed observation is not a positive integer")
                if isinstance(result.get("failed"), bool) or not isinstance(result.get("failed"), int) or int(result.get("failed", -1)) < 0:
                    problems.append(f"{batch_id}: failed observation is not a nonnegative integer")
                if result.get("status") == "passed" and result.get("failed") != 0:
                    problems.append(f"{batch_id}: a passed observation carries nonzero failures")
                if result.get("status") == "failed":
                    head_sha = result.get("head_sha")
                    if not isinstance(head_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", head_sha):
                        problems.append(f"{batch_id}: a failed observation lacks the full lowercase head_sha at which it was observed")
                    if int(result.get("failed", 0)) < 1:
                        problems.append(f"{batch_id}: a failed observation carries zero failures")
                    collected = result.get("collected")
                    if not isinstance(collected, int) or collected != int(result.get("passed", 0)) + int(result.get("failed", 0)):
                        problems.append(f"{batch_id}: a failed observation lacks collected equal to passed plus failed")
                    positions = result.get("failure_positions")
                    if not isinstance(positions, list) or len(positions) != int(result.get("failed", -1)) or any(not isinstance(pos, int) or pos < 1 for pos in positions):
                        problems.append(f"{batch_id}: a failed observation lacks one positive integer progress position per failure")
                    elif len(positions) != len(set(positions)):
                        problems.append(f"{batch_id}: failure positions contain a duplicate")

    invocations = found.get("historical_invocation_boundaries")
    if not isinstance(invocations, list):
        problems.append("historical_invocation_boundaries is missing")
    else:
        if not any(
            isinstance(row, dict)
            and row.get("source") == "wave-26 integration final affected-surface run"
            and "not committed or pinned before execution" in str(row.get("reason"))
            and "volatile process-display residue" in str(row.get("reason"))
            for row in invocations
        ):
            problems.append("the wave-26 invocation boundary is not carried as volatile process-display residue provenance")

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


def _file_rows(root: Path, files: list[str], result_head_sha: str | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rel in files:
        path = root / rel
        if not path.is_file():
            raise ManifestError(f"{rel} named by {INPUT} does not exist")
        data = path.read_bytes()
        row: dict[str, Any] = {
            "path": rel,
            "sha256": _sha256(data),
            "bytes": len(data),
            "static_test_function_count": _static_test_count(path),
        }
        if result_head_sha is not None:
            historical = subprocess.run(
                ["git", "show", f"{result_head_sha}:{rel}"],
                cwd=root,
                capture_output=True,
                check=False,
            )
            if historical.returncode != 0:
                raise ManifestError(f"{rel} cannot be read at result-observation head {result_head_sha}; historical byte provenance is incomplete")
            historical_bytes = historical.stdout
            row["sha256_at_result_head"] = _sha256(historical_bytes)
            row["bytes_at_result_head"] = len(historical_bytes)
            row["current_bytes_equal_result_head"] = data == historical_bytes
        rows.append(row)
    return rows


def _selection_shape(row: dict[str, Any]) -> tuple[Any, ...]:
    return (row.get("interpreter"), tuple(row.get("pytest_args") or ()), tuple(row.get("test_files") or ()))


def preexecution_pin_problems(root: Path, row: dict[str, Any]) -> list[str]:
    """Git-object checks behind a `pre-execution-pin` claim.

    The pin commit must exist, be an ancestor of this checkout's HEAD, and contain the same
    batch id in the same input file with the same interpreter, pytest arguments and test-file
    selection while `result_observation` is still null. This does not prove when the operator
    pressed enter in a shell; it does prove whether the executable selection was committed
    result-free before the result-bearing input could have been written in this history.
    """
    pinning = row.get("execution_pinning")
    if not isinstance(pinning, dict) or pinning.get("mode") != "pre-execution-pin":
        return []
    batch_id = str(row.get("id"))
    pin = pinning.get("pin_commit")
    if pin is None and row.get("result_observation") is None:
        # This is the valid result-free state in which a future batch is first committed.
        # Once the commit exists its hash can be written back together with the execution result.
        return []
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{40}", pin):
        return [f"{batch_id}: pre-execution pin_commit is malformed"]
    problems: list[str] = []

    def git(*args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, check=False)

    if git("cat-file", "-e", f"{pin}^{{commit}}").returncode != 0:
        return [f"{batch_id}: pre-execution pin_commit {pin} is not a commit object in this clone"]
    if git("merge-base", "--is-ancestor", pin, "HEAD").returncode != 0:
        problems.append(f"{batch_id}: pre-execution pin_commit {pin} is not an ancestor of HEAD")
    shown = git("show", f"{pin}:{INPUT}")
    if shown.returncode != 0:
        problems.append(f"{batch_id}: {INPUT} cannot be read at pre-execution pin_commit {pin}")
        return sorted(set(problems))
    try:
        pinned_input = json.loads(shown.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        problems.append(f"{batch_id}: {INPUT} at the pin commit is not readable JSON: {exc}")
        return sorted(set(problems))
    pinned_rows = pinned_input.get("batches") if isinstance(pinned_input, dict) else None
    if not isinstance(pinned_rows, list):
        problems.append(f"{batch_id}: batches is not a list at the pin commit")
        return sorted(set(problems))
    pinned_row = next((item for item in pinned_rows if isinstance(item, dict) and item.get("id") == batch_id), None)
    if pinned_row is None:
        problems.append(f"{batch_id}: the batch id is absent at its claimed pre-execution pin commit")
    else:
        if _selection_shape(pinned_row) != _selection_shape(row):
            problems.append(f"{batch_id}: the executable selection differs from the selection committed at its claimed pre-execution pin")
        if pinned_row.get("result_observation") is not None:
            problems.append(f"{batch_id}: the claimed pre-execution pin already carried a result observation")
    return sorted(set(problems))


def build(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    if problems:
        raise ManifestError("; ".join(problems))
    pin_problems = [problem for row in found["batches"] for problem in preexecution_pin_problems(root, row)]
    if pin_problems:
        raise ManifestError("; ".join(pin_problems))
    batches: list[dict[str, Any]] = []
    for row in found["batches"]:
        result = row.get("result_observation")
        result_head_sha = result.get("head_sha") if isinstance(result, dict) else None
        file_rows = _file_rows(root, list(row["test_files"]), result_head_sha if isinstance(result_head_sha, str) else None)
        argv = [row["interpreter"], "-m", "pytest", *row["pytest_args"], *row["test_files"]]
        static_count = sum(item["static_test_function_count"] for item in file_rows)
        result_out = None
        if result is not None:
            result_out = {
                **result,
                "passed_equals_static_test_function_count": result["passed"] == static_count,
                "command_provenance": (
                    "the file selection is explicit in the authoritative report; the argv is a canonical reconstruction, not a claim about the verifier's literal shell line"
                    if result.get("status") == "passed"
                    else "the file composition is post-hoc historical provenance recovered from volatile residue; the canonical argv is not presented as the original integrator invocation, whose only evidence is the separately pinned volatile residue line, and it is not a pre-execution pin"
                ),
            }
            if result.get("status") == "failed":
                result_out["pytest_item_count_boundary"] = "passed plus failed are pytest collected-item counts; static_test_function_count counts unparametrized Python test functions and need not equal the collected-item count"
        batches.append({
            "id": row["id"],
            "purpose": row["purpose"],
            "evidence_source": row["evidence_source"],
            "evidence_excerpt": row["evidence_excerpt"],
            "selection_provenance": row.get("selection_provenance"),
            "execution_pinning": row.get("execution_pinning"),
            "recovered_composition": row.get("recovered_composition"),
            "observed_invocation_residue": row.get("observed_invocation_residue"),
            "command": {
                "working_directory": "repository root",
                "argv": argv,
                "shell": shlex.join(argv),
            },
            "test_files": file_rows,
            "static_test_function_count": static_count,
            "result_head_file_bytes": (
                {
                    "head_sha": result_head_sha,
                    "all_current_files_equal_result_head": all(bool(item["current_bytes_equal_result_head"]) for item in file_rows),
                    "boundary": "the historical result belongs to the file bytes at head_sha; the canonical command executes whatever bytes the current checkout contains, so a false equality flag means the current command is a modified-surface rerun rather than byte-identical historical reproduction",
                }
                if isinstance(result_head_sha, str)
                else None
            ),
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
        "future_batch_contract": "a future result-bearing batch must use a new batch id with execution_pinning.mode pre-execution-pin; the pin commit must contain the same executable selection with result_observation null before the result-bearing input is written, post-hoc composition recovery is reserved for the pinned wave-26 historical exception, and legacy forward rows cannot acquire results to evade the requirement",
        "source_documents": found["source_documents"],
        "batches": batches,
        "unreconstructed_historical_claims": found["unreconstructed_historical_claims"],
        "historical_invocation_boundaries": found["historical_invocation_boundaries"],
        "historical_boundary": "the wave-24 integration report's 157-passed and 298-passed totals and the wave-25 integration report's 410-passed total remain non-executable historical claims because their exact selections were not recorded; forward reconstruction commands are labelled non-historical and this manifest does not invent those selections. The wave-26 24-file composition and residual invocation are pinned only post hoc from surviving volatile residue; no pre-execution pin or committed integration-time invocation record is claimed",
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
        composition = batch.get("recovered_composition")
        if isinstance(composition, dict):
            lines += ["", f"Recovered composition: newline-joined file list sha256 `{composition['sha256']}` ({composition['bytes']} bytes). {composition['boundary']}"]
        pinning = batch.get("execution_pinning")
        if isinstance(pinning, dict):
            lines += ["", f"Execution pinning: mode `{pinning['mode']}`; pinned before execution: `{str(pinning['pinned_before_execution']).lower()}`. {pinning['provenance']}"]
        residue = batch.get("observed_invocation_residue")
        if isinstance(residue, dict):
            lines += [
                "",
                "Observed invocation residue (volatile post-hoc provenance, not a pre-execution pin):",
                "",
                "```sh",
                residue["pytest_invocation"],
                "```",
                "",
                residue["boundary"],
                "",
            ]
        result = batch["result_observation"]
        if result is None:
            lines.append("No execution result is recorded in this manifest for this batch; running the command is still required before any pass claim.")
        elif result.get("status") == "failed":
            lines.append(
                f"Recorded observation: {result['passed']} passed, {result['failed']} failed ({result['collected']} collected pytest items), attributed to `{result['source']}`. "
                "This is red execution evidence, not validation-green evidence. The file composition is post-hoc historical provenance recovered from volatile residue; the canonical argv is not presented as the original integrator invocation, whose only evidence is the separately pinned volatile residue line, and it is not a pre-execution pin."
            )
        else:
            lines.append(
                f"Recorded observation: {result['passed']} passed, {result['failed']} failed, attributed to `{result['source']}`. "
                "The file selection is authoritative; the argv is a canonical reconstruction, not a claim about the verifier's literal shell line."
            )
        head_bytes = batch.get("result_head_file_bytes")
        if isinstance(head_bytes, dict):
            lines += [
                "",
                f"Result-head byte provenance: historical file bytes are pinned at `{head_bytes['head_sha']}`; all current files equal those bytes: `{str(head_bytes['all_current_files_equal_result_head']).lower()}`. {head_bytes['boundary']}",
            ]
        lines += ["", "Files:", ""]
        lines.extend(
            f"- `{row['path']}` (`{row['static_test_function_count']}` static test functions, sha256 `{row['sha256']}`"
            + (f", result-head sha256 `{row['sha256_at_result_head']}`, current equals result head: `{str(row['current_bytes_equal_result_head']).lower()}`" if "sha256_at_result_head" in row else "")
            + ")"
            for row in batch["test_files"]
        )
        lines.append("")
    lines += [
        "## Historical claims deliberately not reconstructed",
        "",
    ]
    for row in record["unreconstructed_historical_claims"]:
        lines.append(f"- {row['source']}: {row['claimed_passed']} passed is not executable here because {row['reason']}")
    lines += [
        "",
        "## Historical invocation boundaries",
        "",
    ]
    for row in record["historical_invocation_boundaries"]:
        lines.append(f"- {row['source']}: {row['reason']}")
    lines += [
        "",
        "## Boundary",
        "",
        "`python3.11` must resolve to the declared Python 3.11 test environment. Provisioning that environment is necessary to execute a command but is never itself evidence that tests passed. These focused commands are not the full test suite, hosted validation, a rehearsal, or close evidence.",
        "",
        "Future result-bearing batches: " + record["future_batch_contract"] + ".",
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
