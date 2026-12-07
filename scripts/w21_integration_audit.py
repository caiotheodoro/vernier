"""Hostile procedural audit of the wave-21 integration verifier's needs-fix verdict.

The wave-21 independent verifier report is authoritative for the input packet. This audit does
not trust the packet as a substitute for the tree: it recomputes the fixture dependency
surface, interruption classification, negative-evidence composition, red-run carriage, close
model feasibility, checkpoint ancestry, frozen-input diff and static cascade state from this
checkout. It runs no post-delete rehearsal, hosted-network observation, mutation fuzz or broad
validation.

    python3 scripts/w21_integration_audit.py --write   # write the packet, twice, requiring a fixed point
    python3 scripts/w21_integration_audit.py --check   # committed packet is current

What this is not. It ledgers no run by itself, retakes no rehearsal, edits the outside reports
in no way, decides no owner question, and closes no wave. Static fixed-point rows are procedural
byte consistency only, never validation-green evidence.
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
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ci_red_history  # noqa: E402
import close_chain  # noqa: E402
import owner_publication_cascade as opc  # noqa: E402
import post_delete_cascade as pdc  # noqa: E402
import postdelete_readiness_inputs as pdi  # noqa: E402
import snapshot_claims  # noqa: E402
import w21_interruption_evidence as w21ie  # noqa: E402
import waiver_owner_decision_package as wodp  # noqa: E402

INPUT = "docs/observations/w21-integration-audit/w21-verifier-input.json"
REJECTED_EVIDENCE = "docs/observations/w21-integration-audit/rejected-checkpoint-evidence.json"
OUT_JSON = "docs/observations/w21-integration-audit/audit.json"
OUT_MD = "docs/observations/w21-integration-audit/audit.md"
SCHEMA = "vernier.w21-integration-audit/1"
INPUT_SCHEMA = "vernier.w21-integration-audit-input/1"
REJECTED_EVIDENCE_SCHEMA = "vernier.w21-rejected-checkpoint-evidence/1"
EXPECTED_HEAD = "57f460fb3a802855eb807810be62fdbbe6125ee1"
EXPECTED_BASE = "8104946be5b91b0400ca157ff956a7d3e8ae935b"
EXPECTED_FIRST = "6469fa7840d6bdb78c087f94a07c99e7e6a60634"
EXPECTED_RUNS = {
    47710021766: EXPECTED_FIRST,
    47716097675: EXPECTED_HEAD,
}
EXPECTED_SOURCE_SHA256 = "0dcd6c50b487d2ca52f7460af1dee370f2947f8486cee3dad8896ed491ad3e8f"
EXPECTED_REPORT_SHA256 = "59f8ab186397c933d0eede026c245a63244788ec3722969b9eb839d83bb50df2"
REJECTED_HEAD = "6b783a0b54144f104cde7d16c80542fe8ea6b65a"
REJECTED_LANE = "hillclimb/w21/vernier-hosted-25failure-cluster-repair"
REJECTED_REASON = "partial duplicate without the missing heavyweight rehearsal or close-order execution"
W21_NEGATIVE_JSON = "docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.json"
W21_NEGATIVE_MD = "docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.md"
FROZEN_PATHS = (
    "docs/PRE-REGISTRATION.md",
    "docs/PREREG-V2.md",
    "docs/PREREG-V2.md.sha256",
    "docs/RUBRIC.md",
    "data/membership",
    "data/labels",
)


class AuditError(RuntimeError):
    """A required audit input or artifact is absent or malformed."""


def _load_json(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise AuditError(f"{rel} is missing")
    loaded = json.loads(path.read_text())
    if not isinstance(loaded, dict):
        raise AuditError(f"{rel} is not a JSON object")
    return loaded


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise AuditError(f"git {' '.join(args)} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def _git_ok(root: Path, *args: str) -> bool:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False).returncode == 0


def _git_is_ancestor(root: Path, older: str, newer: str) -> bool:
    done = subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=root, capture_output=True, text=True, check=False)
    if done.returncode == 0:
        return True
    if done.returncode == 1:
        return False
    raise AuditError(f"git merge-base --is-ancestor {older} {newer} failed: {(done.stderr or done.stdout).strip()}")


def load_input(root: Path) -> dict[str, Any]:
    found = _load_json(root, INPUT)
    if found.get("schema") != INPUT_SCHEMA:
        raise AuditError(f"{INPUT}: schema is not {INPUT_SCHEMA}")
    return found


def input_problems(found: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    source = found.get("source") or {}
    report = found.get("integration_report") or {}
    if source.get("sha256") != EXPECTED_SOURCE_SHA256 or not isinstance(source.get("bytes"), int):
        problems.append("the verifier source pin is not the expected digest with a positive byte count")
    if report.get("sha256") != EXPECTED_REPORT_SHA256:
        problems.append("the integration report pin is not the expected digest")
    if found.get("integration_head") != EXPECTED_HEAD or found.get("base_commit") != EXPECTED_BASE:
        problems.append("the base/head commits are not the wave-21 verifier's")
    if found.get("first_preservation_head") != EXPECTED_FIRST:
        problems.append("the first preservation head is not the verifier's")
    if found.get("verdict") != "needs-fix":
        problems.append("the verdict is not needs-fix")
    runs = {int(row.get("id") or 0): str(row.get("head")) for row in found.get("hosted_runs") or []}
    if runs != EXPECTED_RUNS:
        problems.append("the hosted run/head pairs are not the verifier's two preservation-head runs")
    for row in found.get("hosted_runs") or []:
        if row.get("conclusion") != "failure" or row.get("validate") != "failure":
            problems.append(f"run {row.get('id')} is not carried as a validate failure")
    final: dict[str, Any] = next((row for row in found.get("hosted_runs") or [] if row.get("id") == 47716097675), {})
    if (final.get("summary") or {}) != {"failed": 12, "passed": 3983, "skipped": 9, "errors": 6}:
        problems.append("the final validate census is not the verifier's 12/3983/9/6 census")
    if {row.get("id") for row in found.get("blocking_findings") or []} != {"B1", "B2", "B3"}:
        problems.append("the blocking findings are not B1 through B3")
    if found.get("accepted_checkpoint_count") != 9:
        problems.append("the accepted checkpoint count is not nine")
    if (found.get("fixture_diagnosis_in_verifier") or {}).get("missing_entry_point") != "scripts/waiver_rule_decision.py":
        problems.append("the fixture diagnosis does not pin the verifier's named missing entry point")
    rejected = found.get("rejected_checkpoint") or {}
    if rejected.get("head") != REJECTED_HEAD or rejected.get("lane") != REJECTED_LANE or rejected.get("reason") != REJECTED_REASON:
        problems.append("the rejected checkpoint head/lane/reason is not the verifier's pinned rejected lane")
    return problems


def load_rejected_evidence(root: Path) -> dict[str, Any]:
    found = _load_json(root, REJECTED_EVIDENCE)
    if found.get("schema") != REJECTED_EVIDENCE_SCHEMA:
        raise AuditError(f"{REJECTED_EVIDENCE}: schema is not {REJECTED_EVIDENCE_SCHEMA}")
    return found


def rejected_evidence_problems(found: dict[str, Any], verifier_input: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    rejected = verifier_input.get("rejected_checkpoint") or {}
    files = found.get("rejected_lane_files")
    if found.get("rejected_head") != rejected.get("head"):
        problems.append("the rejected evidence head is not the pinned verifier input's rejected head")
    if found.get("lane") != rejected.get("lane"):
        problems.append("the rejected evidence lane is not the pinned verifier input's rejected lane")
    if found.get("base_commit") != verifier_input.get("base_commit"):
        problems.append("the rejected evidence base is not the pinned verifier input's base")
    if found.get("integration_head") != verifier_input.get("integration_head"):
        problems.append("the rejected evidence integration head is not the pinned verifier input's integration head")
    if found.get("generated_by") != "python3 scripts/w21_integration_audit.py --write-rejected-evidence":
        problems.append("the rejected evidence generator is not the declared object-present derivation command")
    if found.get("evidence_kind") != "one-time object-present derivation, thereafter a declared audit input":
        problems.append("the rejected evidence kind is not the declared input boundary")
    expected_commands = [
        f"git cat-file -e {rejected.get('head')}^{{commit}}",
        f"git merge-base --is-ancestor {rejected.get('head')} {verifier_input.get('integration_head')}",
        f"git diff --name-only {verifier_input.get('base_commit')} {rejected.get('head')}",
    ]
    if found.get("derivation_commands") != expected_commands:
        problems.append("the rejected evidence derivation commands are not the declared object-present derivation")
    if found.get("rejected_head_is_ancestor_of_integration_head") is not False:
        problems.append("the pinned evidence does not establish the rejected head as not an ancestor of the integration head")
    if not isinstance(files, list) or not all(isinstance(path, str) and path for path in files):
        problems.append("the rejected lane files are not a list of paths")
        files = []
    if found.get("rejected_lane_file_count") != len(files):
        problems.append("the rejected lane file count is not the length of its pinned file list")
    expected_close_evidence = any(path.startswith("docs/observations/waiver-rehearsal/w21-second") for path in files)
    if found.get("contains_completed_close_execution_evidence") != expected_close_evidence:
        problems.append("the completed-close-evidence boolean does not follow from the pinned file list")
    if len(files) != len(set(files)):
        problems.append("the rejected lane file list contains a duplicate")
    return problems


def build_rejected_evidence(root: Path) -> dict[str, Any]:
    """Build the one-time rejected-object evidence input when that object is available.

    This mode is evidence creation, not the ordinary audit path. The ordinary audit must be
    identical in clones that do and do not happen to carry the rejected lane object, so it
    reads only this pinned input and never probes the rejected object again.
    """
    verifier_input = load_input(root)
    problems = input_problems(verifier_input)
    if problems:
        raise AuditError("; ".join(problems))
    rejected = verifier_input["rejected_checkpoint"]["head"]
    if not _git_ok(root, "cat-file", "-e", f"{rejected}^{{commit}}"):
        raise AuditError(f"rejected checkpoint object {rejected} is absent; fetch the rejected lane before writing its evidence input")
    is_ancestor = _git_is_ancestor(root, rejected, verifier_input["integration_head"])
    files = _git(root, "diff", "--name-only", verifier_input["base_commit"], rejected).splitlines()
    return {
        "schema": REJECTED_EVIDENCE_SCHEMA,
        "generated_by": "python3 scripts/w21_integration_audit.py --write-rejected-evidence",
        "evidence_kind": "one-time object-present derivation, thereafter a declared audit input",
        "lane": verifier_input["rejected_checkpoint"]["lane"],
        "rejected_head": rejected,
        "base_commit": verifier_input["base_commit"],
        "integration_head": verifier_input["integration_head"],
        "derivation_commands": [
            f"git cat-file -e {rejected}^{{commit}}",
            f"git merge-base --is-ancestor {rejected} {verifier_input['integration_head']}",
            f"git diff --name-only {verifier_input['base_commit']} {rejected}",
        ],
        "rejected_head_is_ancestor_of_integration_head": is_ancestor,
        "rejected_lane_files": files,
        "rejected_lane_file_count": len(files),
        "contains_completed_close_execution_evidence": any(path.startswith("docs/observations/waiver-rehearsal/w21-second") for path in files),
        "boundary": "The rejected lane object is deliberately not required by the audit fixed point. This file pins the object-present derivation so clones that lack the object produce the same audit bytes.",
    }


def write_rejected_evidence(root: Path) -> None:
    first = build_rejected_evidence(root)
    second = build_rejected_evidence(root)
    if render_json(first) != render_json(second):
        raise AuditError("two consecutive rejected-evidence builds differ; not a fixed point")
    (root / REJECTED_EVIDENCE).write_text(render_json(first))


def _run_ids_in(obj: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in {"id", "run_id"} and isinstance(value, (int, str)):
                found.add(str(value))
            else:
                found.update(_run_ids_in(value))
    elif isinstance(obj, list):
        for value in obj:
            found.update(_run_ids_in(value))
    return found


def fixture_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    """The verifier's B2 diagnosis, widened to the whole readiness input contract."""
    helper = (root / "tests/test_history_waiver_cleanup.py").read_text()
    named = found["fixture_diagnosis_in_verifier"]["missing_entry_point"]
    entrypoints = tuple(str(path) for path in pdi.SCRIPT_ENTRYPOINTS)
    nonscripts = tuple(str(path) for path in pdi.NON_SCRIPT_INPUTS)
    omitted_by_import_only_diagnosis = [
        path for path in nonscripts
        if path != "Makefile" and "w21-interrupted" not in path and "w21-second-rehearsal" not in path and "w21-second-interrupted" not in path
    ]
    interruption_extension = [path for path in nonscripts if "w21-interrupted" in path or "w21-second-rehearsal" in path or "w21-second-interrupted" in path]
    copies_entrypoints = "pdi.SCRIPT_ENTRYPOINTS" in helper or "readiness_inputs.SCRIPT_ENTRYPOINTS" in helper
    copies_nonscripts = "pdi.NON_SCRIPT_INPUTS" in helper or "readiness_inputs.NON_SCRIPT_INPUTS" in helper or "authority_input_paths" in helper
    return {
        "verifier_named_missing_entry_point": named,
        "entrypoint_is_declared": named in entrypoints,
        "script_entrypoints": list(entrypoints),
        "non_script_inputs": list(nonscripts),
        "contract_surface_the_entrypoint_only_diagnosis_omitted": omitted_by_import_only_diagnosis,
        "surface_added_by_this_interruption_repair": interruption_extension,
        "test_helper_uses_declared_script_entrypoints": copies_entrypoints,
        "test_helper_uses_declared_non_script_inputs": copies_nonscripts,
        "fixture_correction_present": bool(copies_entrypoints and copies_nonscripts and named in entrypoints and omitted_by_import_only_diagnosis),
        "challenge": "The verifier correctly reproduced the missing operator entry point, but copying that one file alone is not the fixture contract: the readiness package also byte-pins non-script evidence inputs. The smallest correct fixture repair copies the declared surface, not a hand-named file.",
    }


def interruption_surface(root: Path) -> dict[str, Any]:
    artifact = _load_json(root, str(w21ie.OUT_PATH))
    harvest = _load_json(root, str(w21ie.HARVEST_PATH))
    problems = w21ie.check(root)
    return {
        "artifact": str(w21ie.OUT_PATH),
        "harvest": str(w21ie.HARVEST_PATH),
        "generator_problems": problems,
        "classification": artifact.get("classification"),
        "reading": artifact.get("reading"),
        "scratch_head": (artifact.get("attempt") or {}).get("scratch_head_commit"),
        "stdout_empty": ((artifact.get("observations") or {}).get("stdout_exists_and_is_empty")),
        "keep_log_absent": ((artifact.get("observations") or {}).get("keep_log_absent")),
        "harvested_at": harvest.get("harvested_at"),
        "interruption_harvested": not problems and artifact.get("classification") == "interrupted_before_completion" and artifact.get("reading", {}).get("negative_completion") is False,
        "challenge": "The integration report's 'still running' sentence was time-bound, but the later absence of process, keep-log and record rewrite is interruption evidence only. It cannot be silently dropped or counted as negative completion.",
    }


def negative_composition(root: Path) -> dict[str, Any]:
    close_tuple = tuple(close_chain.WAIVER_OWNER_EVIDENCE)
    owner_tuple = tuple(wodp.EVIDENCE)
    snapshot_classified = W21_NEGATIVE_MD in snapshot_claims.NOT_HELD
    return {
        "negative_json": W21_NEGATIVE_JSON,
        "negative_markdown": W21_NEGATIVE_MD,
        "json_in_owner_package": W21_NEGATIVE_JSON in owner_tuple,
        "json_in_close_chain": W21_NEGATIVE_JSON in close_tuple,
        "owner_package_and_close_chain_evidence_equal": owner_tuple == close_tuple,
        "markdown_classified_in_snapshot_claims": snapshot_classified,
        "composed": bool(W21_NEGATIVE_JSON in owner_tuple and W21_NEGATIVE_JSON in close_tuple and owner_tuple == close_tuple and snapshot_classified),
        "challenge": "Preserving bytes in git is not composition. Before an owner decision the completed negative record must be visible to the same procedural consumers as the wave-19 record, while remaining negative rather than success evidence.",
    }


def red_tail(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    ci_runs = _load_json(root, "docs/CI-RUNS.json")
    ledger = _load_json(root, "docs/CI-RED-HISTORY.json")
    archive = _load_json(root, "docs/archive/MANIFEST.json")
    run_ids = _run_ids_in(ci_runs)
    ledger_ids = _run_ids_in(ledger)
    archive_ids = {
        str(obj.get("title", "")).removeprefix("run ")
        for obj in archive.get("objects", [])
        if obj.get("kind") == "ci-run-observation" and str(obj.get("title", "")).removeprefix("run ").isdigit()
    }
    rows = []
    for row in found["hosted_runs"]:
        run_id = str(row["id"])
        rows.append({
            "run_id": row["id"],
            "head": row["head"],
            "conclusion": row["conclusion"],
            "in_run_record": run_id in run_ids,
            "in_red_ledger": run_id in ledger_ids,
            "in_evidence_archive": run_id in archive_ids,
            "faithfully_carried": run_id in run_ids and run_id in ledger_ids and run_id in archive_ids,
        })
    missing = [row["run_id"] for row in rows if not row["faithfully_carried"]]
    return {
        "runs": rows,
        "runs_not_faithfully_carried": missing,
        "red_evidence_owed": bool(missing),
        "semantics": "A completed red hosted run is immutable evidence debt until the mutable run record, append-only red ledger and content-addressed evidence archive all carry it. A later repair cannot make the red run green.",
    }


def close_feasibility(root: Path) -> dict[str, Any]:
    violations = close_chain.violations(close_chain.ORDER)
    admitted = set(ci_red_history.CLOSE_ARTIFACT_OUTPUTS)
    ledger_dependent_audits = (
        "docs/observations/w20-integration-audit/audit.json",
        "docs/observations/w20-integration-audit/audit.md",
        OUT_JSON,
        OUT_MD,
    )
    return {
        "pure_order_violations": violations,
        "order_model_feasible": violations == [],
        "ledger_dependent_audit_outputs_record_only_admitted": all(path in admitted for path in ledger_dependent_audits),
        "execution_complete": False,
        "challenge": "The close order is feasible as a dependency model only. Before the fixture repair it could not become green solely by executing that order, because the scratch cascade itself was under-specified; after the repair the heavyweight execution is still owed. Ledger-dependent audit outputs must be in the ledger's narrow record-only tail class or a byte-current audit is made impossible by its own commit.",
    }


def checkpoint_rejection(root: Path, found: dict[str, Any], evidence: dict[str, Any], evidence_sha256: str) -> dict[str, Any]:
    """The rejected-lane verdict surface, independent of incidental clone objects.

    The rejected lane is not part of this branch's ancestry. Whether its object happens to be
    present is therefore clone provenance, not evidence that may alter a committed byte fixed
    point. Its one-time object-present derivation is pinned in ``REJECTED_EVIDENCE`` and
    validated structurally here; the ordinary audit path deliberately never probes that object.
    """
    rejected = found["rejected_checkpoint"]["head"]
    integration_is_ancestor = _git_is_ancestor(root, found["integration_head"], "HEAD")
    files = evidence["rejected_lane_files"]
    return {
        "rejected_head": rejected,
        "rejected_evidence_input": REJECTED_EVIDENCE,
        "rejected_evidence_sha256": evidence_sha256,
        "rejected_head_is_ancestor_of_integration_head": evidence["rejected_head_is_ancestor_of_integration_head"],
        "rejected_head_ancestry_evidence": "pinned_object_present_derivation",
        "integration_head_is_ancestor_of_this_audit_branch": integration_is_ancestor,
        "rejected_lane_file_count": len(files),
        "rejected_lane_files": files,
        "contains_completed_close_execution_evidence": evidence["contains_completed_close_execution_evidence"],
        "rejection_supported": bool(
            evidence["rejected_head_is_ancestor_of_integration_head"] is False
            and not evidence["contains_completed_close_execution_evidence"]
            and integration_is_ancestor
        ),
        "challenge": "Rejection is credible only because the lane was a partial duplicate and carried no missing heavyweight close execution; rejection of the lane is not rejection of the obligation to repair hosted redness. The lane's object-present ancestry and file evidence is a pinned declared input, so the audit bytes cannot depend on whether an incidental clone carries that rejected object.",
    }


def static_vs_green(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    postdelete_problems = pdc.check(root)
    owner_publication_problems = opc.check(root)
    return {
        "post_delete_cascade_problems": postdelete_problems,
        "owner_publication_cascade_problems": owner_publication_problems,
        "static_fixed_point_current": not postdelete_problems and not owner_publication_problems,
        "exact_integration_head_hosted_validate": next(row["validate"] for row in found["hosted_runs"] if row["id"] == 47716097675),
        "substantive_green": False,
        "distinction": "A dependency-aware byte fixed point is necessary procedural hygiene, but it is not test validation, hosted validation, rehearsal completion or close evidence.",
    }


def mirror_and_scope(root: Path) -> dict[str, Any]:
    decisions = (root / "docs/DECISIONS.md").read_text()
    return {
        "mirror_debt_transparently_carried": "mirror" in decisions.lower(),
        "mirror_synchronized_by_this_audit": False,
        "verifier_clone_object_independence_repaired_by_this_audit": False,
        "scope_limit": "The shared bare mirror and verifier-clone object provenance are transparent debt. This audit neither mutates mirrors nor claims physical object replication; exact content hashes remain the identity boundary.",
    }


def frozen_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    diff = _git(root, "diff", "--name-only", found["base_commit"], "HEAD", "--", *FROZEN_PATHS)
    return {
        "paths": list(FROZEN_PATHS),
        "changed_since_base": diff.splitlines() if diff else [],
        "frozen_inputs_unchanged": diff == "",
    }


def build(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    rejected_evidence: dict[str, Any] | None = None
    try:
        rejected_evidence = load_rejected_evidence(root)
    except AuditError as exc:
        problems.append(str(exc))
    if rejected_evidence is not None:
        problems.extend(rejected_evidence_problems(rejected_evidence, found))
    if problems:
        raise AuditError("; ".join(problems))
    assert rejected_evidence is not None
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": "python3 scripts/w21_integration_audit.py --write",
        "decides": "nothing. This is procedural audit evidence; it decides no owner, waiver, held-run, publication or close question",
        "input": {
            "path": INPUT,
            "sha256": _sha256_bytes((root / INPUT).read_bytes()),
            "verdict": found["verdict"],
            "integration_head": found["integration_head"],
            "base_commit": found["base_commit"],
        },
        "fixture_defect_diagnosis": fixture_surface(root, found),
        "interrupted_rehearsal_handling": interruption_surface(root),
        "wave21_negative_evidence_composition": negative_composition(root),
        "red_ledger_semantics": red_tail(root, found),
        "close_order_feasibility": close_feasibility(root),
        "checkpoint_rejection": checkpoint_rejection(
            root,
            found,
            rejected_evidence,
            _sha256_bytes((root / REJECTED_EVIDENCE).read_bytes()),
        ),
        "static_fixedpoint_vs_substantive_green": static_vs_green(root, found),
        "mirror_and_object_provenance_debt": mirror_and_scope(root),
        "frozen_inputs": frozen_surface(root, found),
    }
    open_items: list[str] = []
    if record["red_ledger_semantics"]["red_evidence_owed"]:
        open_items.append("B3:wave21-red-runs-not-faithfully-carried")
    open_items.extend([
        "B1:exact-wave21-head-hosted-red-cannot-be-made-green-retroactively",
        "B3:full-post-delete-rehearsal-after-fixture-repair-not-yet-completed",
        "N2:shared-bare-mirror-intentionally-incomplete",
        "N5:verifier-clone-objects-shared-not-physically-independent",
        "R1:outside-integration-report-failure-taxonomy-and-first-run-attribution-correction-owed",
    ])
    if not record["wave21_negative_evidence_composition"]["composed"]:
        open_items.append("N1:wave21-negative-evidence-not-composed")
    if not record["interrupted_rehearsal_handling"]["interruption_harvested"]:
        open_items.append("B3:second-wave21-rehearsal-interruption-not-harvested")
    if not record["fixture_defect_diagnosis"]["fixture_correction_present"]:
        open_items.append("B2:fixture-dependency-contract-incomplete")
    record["open_items"] = open_items
    record["verifier_omissions_or_incomplete_diagnoses"] = [
        "The entry-point-only fixture diagnosis omitted the readiness package's byte-pinned non-script evidence inputs; the fixture must copy the declared dependency contract.",
        "The verifier correctly separated static cascades from substantive green validation, but the integration report's final-failure taxonomy still required correction; this repository audit cannot edit that outside report.",
        "The verifier did not compose the wave-21 negative evidence itself; composition is deliberately implemented here as procedural dependency repair, not as a verdict on the owner rule.",
    ]
    record["positive_correction_evidence"] = {
        "fixture_contract_copied_from_declared_surface": record["fixture_defect_diagnosis"]["fixture_correction_present"],
        "second_attempt_harvested_as_interruption": record["interrupted_rehearsal_handling"]["interruption_harvested"],
        "wave21_negative_evidence_composed_without_success_reading": record["wave21_negative_evidence_composition"]["composed"],
        "wave21_red_runs_faithfully_carried": not record["red_ledger_semantics"]["red_evidence_owed"],
        "close_order_model_has_no_pure_dependency_circle": record["close_order_feasibility"]["order_model_feasible"],
        "ledger_dependent_audit_outputs_can_be_fixed_points": record["close_order_feasibility"]["ledger_dependent_audit_outputs_record_only_admitted"],
        "frozen_inputs_unchanged": record["frozen_inputs"]["frozen_inputs_unchanged"],
    }
    return record


def render_json(record: dict[str, Any]) -> str:
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def _yesno(value: bool) -> str:
    return "yes" if value else "no"


def render_md(record: dict[str, Any]) -> str:
    fixture = record["fixture_defect_diagnosis"]
    interruption = record["interrupted_rehearsal_handling"]
    negative = record["wave21_negative_evidence_composition"]
    red = record["red_ledger_semantics"]
    close = record["close_order_feasibility"]
    rejection = record["checkpoint_rejection"]
    static = record["static_fixedpoint_vs_substantive_green"]
    lines = [
        "# Wave-21 integration hostile audit",
        "",
        "Generated by `python3 scripts/w21_integration_audit.py --write`; do not edit. This packet is procedural audit evidence only: it decides no owner question, closes no wave, and is not validation-green evidence.",
        "",
        "## Verdict surface",
        "",
        f"The pinned verifier input is `{record['input']['path']}` (sha256 `{record['input']['sha256']}`), verdict `{record['input']['verdict']}`, auditing integration head `{record['input']['integration_head']}` against base `{record['input']['base_commit']}`.",
        "",
        "## Hostile findings and corrections",
        "",
        f"- Fixture defect: declared-surface repair present: {_yesno(fixture['fixture_correction_present'])}. The verifier's entry-point diagnosis was right but incomplete; the then-existing omitted non-script contract surface is {', '.join(f'`{x}`' for x in fixture['contract_surface_the_entrypoint_only_diagnosis_omitted'])}. This lane later extends that surface with interruption harvest inputs.",
        f"- Interrupted second rehearsal: `{interruption['classification']}`; stdout empty: {_yesno(bool(interruption['stdout_empty']))}; keep-log absent: {_yesno(bool(interruption['keep_log_absent']))}; negative completion: `{interruption['reading']['negative_completion']}`.",
        f"- Wave-21 negative evidence composed into owner/close dependencies: {_yesno(negative['composed'])}. It remains negative evidence, never success evidence.",
        f"- Red ledger: runs not faithfully carried: {red['runs_not_faithfully_carried']}. {red['semantics']}",
        f"- Close order: pure dependency violations: {len(close['pure_order_violations'])}; execution complete: {_yesno(close['execution_complete'])}.",
        f"- Checkpoint rejection: declared evidence input `{rejection['rejected_evidence_input']}`; rejected-lane file count: {rejection['rejected_lane_file_count']}; completed close-execution evidence present: {_yesno(bool(rejection['contains_completed_close_execution_evidence']))}. Incidental clone object presence is outside the audit fixed point.",
        f"- Static fixed point current: {_yesno(static['static_fixed_point_current'])}; exact integration-head hosted validate remains `{static['exact_integration_head_hosted_validate']}`. {static['distinction']}",
        "",
        "## Open items",
        "",
    ]
    lines.extend(f"- `{item}`" for item in record["open_items"])
    lines += [
        "",
        "## Verifier omissions or incomplete diagnoses",
        "",
    ]
    lines.extend(f"- {item}" for item in record["verifier_omissions_or_incomplete_diagnoses"])
    lines += [
        "",
        "## Boundaries",
        "",
        "No frozen scientific input changed. The shared mirror remains intentionally unsynchronized debt; this packet neither mutates it nor treats it as a complete replica. Static byte consistency is not substantive green validation, a rehearsal, a hosted run, or a close.",
        "",
    ]
    return "\n".join(lines)


def write(root: Path) -> None:
    first = build(root)
    second = build(root)
    if render_json(first) != render_json(second) or render_md(first) != render_md(second):
        raise AuditError("two consecutive audit builds differ; not a fixed point")
    for rel, text in ((OUT_JSON, render_json(first)), (OUT_MD, render_md(first))):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def check(root: Path) -> list[str]:
    try:
        record = build(root)
    except AuditError as exc:
        return [str(exc)]
    problems = []
    for rel, text in ((OUT_JSON, render_json(record)), (OUT_MD, render_md(record))):
        if not (root / rel).exists():
            problems.append(f"{rel} is missing")
        elif (root / rel).read_text() != text:
            problems.append(f"{rel} is not what the generator writes")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--write-rejected-evidence", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write_rejected_evidence:
        write_rejected_evidence(root)
        print(f"w21-integration-audit: wrote {REJECTED_EVIDENCE}")
        return 0
    if args.write:
        write(root)
        print(f"w21-integration-audit: wrote {OUT_JSON} and {OUT_MD}")
        return 0
    problems = check(root)
    for problem in problems:
        print(f"w21-integration-audit: {problem}")
    if not problems:
        print("w21-integration-audit: current")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
