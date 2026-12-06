"""Hostile procedural audit of the wave-20 integration verifier's needs-fix verdict.

The wave-20 independent verifier report is authoritative for this packet. The report itself
lives outside the repository, so `w20-verifier-input.json` pins its path, byte count, SHA-256,
head, hosted runs and failure classification. This generator does not trust that input as a
substitute for the tree: every section that can be checked cheaply is recomputed from committed
artifacts or git objects. Expensive hosted observation, mutation-fuzz, adoption-package,
post-delete rehearsal and full-validation work is explicitly outside this lightweight audit.

    python3 scripts/w20_integration_audit.py --write   # rewrite the packet twice; require a fixed point
    python3 scripts/w20_integration_audit.py --check   # the committed packet is current

What this is not. It ledgers no red run, archives no wave-20 report, retakes no snapshot or
rehearsal, decides no owner question, and closes no wave. A positive row here means only that
one narrow procedural claim is supported by the bytes this checkout carries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import close_chain  # noqa: E402
import evidence_archive  # noqa: E402
import secret_scan  # noqa: E402
import snapshot_claims  # noqa: E402
import waiver_owner_decision_package as wodp  # noqa: E402

INPUT = "docs/observations/w20-integration-audit/w20-verifier-input.json"
OUT_JSON = "docs/observations/w20-integration-audit/audit.json"
OUT_MD = "docs/observations/w20-integration-audit/audit.md"
OUTPUTS = (OUT_JSON, OUT_MD)
SCHEMA = "vernier.w20-integration-audit/1"
INPUT_SCHEMA = "vernier.w20-integration-audit-input/1"
EXPECTED_HEAD = "8104946be5b91b0400ca157ff956a7d3e8ae935b"
EXPECTED_BASE = "7f300c3aa5ced6d8d917c6a1b2703bdc34909585"
EXPECTED_PARENT = "530cf1b012dfdaa341448eb2190ae341dbf70af3"
EXPECTED_RUNS = {
    47684720018: "a73c58f006ea5d3af311f031cfaced4a40e91b9b",
    47685294283: EXPECTED_HEAD,
}
EXPECTED_SOURCE_SHA256 = "2da171197b1ba608dc013f9cadb4b8a91226d743c5357f5bc7f9b38a32cb8061"
EXPECTED_REPORT_SHA256 = "2629c4a5641ca43af2ac2f5e6c477b518462e9888ff4d4f5d5b8189186e20127"
SNAPSHOT_FILES = {
    "docs/AVAILABILITY.json",
    "docs/AVAILABILITY.md",
    "docs/HF-PUBLISH-PLAN.json",
    "docs/HF-PUBLISH-PLAN.md",
}
NEGATIVE_EVIDENCE_JSON = "docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json"
NEGATIVE_EVIDENCE_MD = "docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.md"
BOUNDARY_ARTIFACTS = (
    "docs/REGISTERED-BOUNDARY-FUZZ.json",
    "docs/boundary/BOUNDARY-ADOPTION-DECISION.json",
    "docs/boundary/REGISTERED-BOUNDARY-SURVIVORS.json",
)
FROZEN_PATHS = (
    "docs/PRE-REGISTRATION.md",
    "docs/PREREG-V2.md",
    "docs/PREREG-V2.md.sha256",
    "docs/RUBRIC.md",
    "data/membership",
    "data/labels",
)


class AuditError(RuntimeError):
    """The pinned input or a required artifact is absent or malformed."""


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


def _sha256_file(root: Path, rel: str) -> str:
    return _sha256_bytes((root / rel).read_bytes())


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise AuditError(f"git {' '.join(args)} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def _git_show(root: Path, commit: str, rel: str) -> str:
    return _git(root, "show", f"{commit}:{rel}")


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
    if report.get("sha256") != EXPECTED_REPORT_SHA256 or report.get("draft") is not True:
        problems.append("the integration report pin does not carry the expected draft report digest")
    if found.get("integration_head") != EXPECTED_HEAD or found.get("base_commit") != EXPECTED_BASE:
        problems.append("the base/head commits are not the wave-20 verifier's")
    if found.get("snapshot_parent") != EXPECTED_PARENT:
        problems.append("the snapshot parent is not the wave-20 verifier's")
    if found.get("verdict") != "needs-fix":
        problems.append("the verdict is not needs-fix")
    runs = {int(row.get("id") or 0): str(row.get("head")) for row in found.get("hosted_runs") or []}
    if runs != EXPECTED_RUNS:
        problems.append("the hosted run/head pairs are not the verifier's two snapshot-head runs")
    for row in found.get("hosted_runs") or []:
        if row.get("conclusion") != "failure" or row.get("validate") != "failure":
            problems.append(f"run {row.get('id')} is not carried as a validate failure")
    summary = found.get("final_validate_summary") or {}
    if summary != {"failed": 25, "passed": 3920, "skipped": 10}:
        problems.append("the final validate summary is not the verifier's 25/3920/10 census")
    classification = found.get("failure_classification") or {}
    if classification.get("substantive_or_generated_provenance") != 14 or classification.get("operational_cascade_or_currency") != 11:
        problems.append("the substantive/cascade split is not the verifier's 14/11 classification")
    if len(classification.get("test_files") or []) != 12:
        problems.append("the failure census does not name twelve test files")
    if {row.get("id") for row in found.get("blocking_findings") or []} != {"B1", "B2", "B3", "B4"}:
        problems.append("the blocking findings are not B1 through B4")
    return problems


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


def red_tail_evidence(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    """Whether the two completed wave-20 red runs are in the run record and immutable ledger."""
    ci_runs = _load_json(root, "docs/CI-RUNS.json")
    ledger = _load_json(root, "docs/CI-RED-HISTORY.json")
    run_ids = _run_ids_in(ci_runs)
    ledger_ids = _run_ids_in(ledger)
    rows = []
    for row in found.get("hosted_runs") or []:
        run_id = str(row["id"])
        rows.append(
            {
                "run_id": row["id"],
                "head": row["head"],
                "kind": row.get("kind"),
                "in_run_record": run_id in run_ids,
                "in_red_ledger": run_id in ledger_ids,
                "faithfully_carried": run_id in run_ids and run_id in ledger_ids,
            }
        )
    missing = [row["run_id"] for row in rows if not row["faithfully_carried"]]
    return {
        "runs": rows,
        "red_evidence_owed": bool(missing),
        "runs_not_faithfully_carried": missing,
        "what": "The verifier says both runs finished red. Faithful carriage requires both the mutable run record and the append-only red ledger; absence here is evidence debt, not a claim the runs were green.",
    }


def composition_surface(root: Path) -> dict[str, Any]:
    """The two half-composed negative-evidence consumers named in verifier B3."""
    close_composed = tuple(wodp.EVIDENCE) == close_chain.WAIVER_OWNER_EVIDENCE
    snapshot_classified = NEGATIVE_EVIDENCE_MD in snapshot_claims.NOT_HELD
    classification_errors = snapshot_claims.classification_errors(root)
    return {
        "negative_evidence_json": NEGATIVE_EVIDENCE_JSON,
        "negative_evidence_markdown": NEGATIVE_EVIDENCE_MD,
        "owner_package_and_close_chain_evidence_equal": close_composed,
        "markdown_classified_in_snapshot_claims": snapshot_classified,
        "snapshot_classification_error_count": len(classification_errors),
        "snapshot_classification_errors": classification_errors,
        "b3_composition_repaired": bool(close_composed and snapshot_classified and not classification_errors),
        "what": "B3 was not about whether the negative rehearsal was good news. It was about composition: every procedural consumer has to know the evidence object exists. These booleans are derived, not typed.",
    }


def boundary_surface(root: Path) -> dict[str, Any]:
    """Digest-level evidence for verifier B2, without rerunning the mutation corpus."""
    gate_rel = "scripts/check_registered_boundaries.py"
    current_gate = _sha256_file(root, gate_rel)
    rows = []
    for rel in BOUNDARY_ARTIFACTS:
        data = _load_json(root, rel)
        pinned = str(data.get("gate_sha256") or "")
        rows.append({"file": rel, "pinned_gate_sha256": pinned, "matches_current_gate": pinned == current_gate})
    test_text = (root / "tests/test_fuzz_registered_boundaries.py").read_text()
    sentinel = re.search(r"_GATE_SINCE_THE_SECOND_LISTS\s*=\s*\(\"([0-9a-f]{64})\",\s*\"(D\d+)\"\)", test_text)
    sentinel_digest = sentinel.group(1) if sentinel else None
    sentinel_entry = sentinel.group(2) if sentinel else None
    fuzz = _load_json(root, "docs/REGISTERED-BOUNDARY-FUZZ.json")
    postdelete_mutants = sum("POSTDELETE-NEGATIVE-EVIDENCE" in str(mutant) for mutant in fuzz.get("mutants") or [])
    gate_source = (root / gate_rel).read_text()
    postdelete_admission_present = "docs/POSTDELETE-NEGATIVE-EVIDENCE.json" in gate_source and "wrapper_says_does_not_hold" in gate_source
    stale = [row["file"] for row in rows if not row["matches_current_gate"]]
    incomplete = bool(stale or sentinel_digest != current_gate or postdelete_mutants == 0)
    return {
        "current_gate_sha256": current_gate,
        "artifacts": rows,
        "artifacts_with_stale_gate_digest": stale,
        "test_sentinel": {"digest": sentinel_digest, "entry": sentinel_entry, "matches_current_gate": sentinel_digest == current_gate},
        "postdelete_negative_evidence_mutant_rows_in_committed_fuzz_report": postdelete_mutants,
        "postdelete_boolean_admission_present_in_gate": postdelete_admission_present,
        "retake_incomplete": incomplete,
        "what": "The narrow gate repair can be correct while every downstream artifact that pins its digest is stale. This section checks digests and corpus coverage only; it does not run the fuzz or adoption rehearsals.",
    }


def archive_surface(root: Path) -> dict[str, Any]:
    """Existing archive correctness, and the separate fact that wave 20 is not yet archived."""
    findings, _notes = evidence_archive.check(root)
    manifest = evidence_archive.load_manifest(root)
    wave20_entries = [entry for entry in manifest.get("objects") or [] if int(entry.get("wave") or 0) == 20]
    closures = evidence_archive.wave_closure(root, manifest)
    wave20_closure = next((row for row in closures if int(row.get("wave") or 0) == 20), None)
    return {
        "existing_archive_check_finding_count": len(findings),
        "existing_archive_check_findings": findings,
        "wave20_object_count": len(wave20_entries),
        "wave20_closure_state": wave20_closure.get("state") if wave20_closure else "absent",
        "wave20_archive_closed": bool(wave20_closure and wave20_closure.get("state") == "closed"),
        "archive_correctness_supports_verifier": not findings,
        "what": "Existing-archive correctness is distinct from the wave-20 closure state. Before the wave-20 archive lane, correctness without wave-20 objects corroborated archive debt; after it, correctness with a closed wave-20 record corroborates the repair. Neither is a validation verdict.",
    }


def secret_waiver_surface(root: Path) -> dict[str, Any]:
    """The precise width of the one work-tree waiver; the match itself is never printed."""
    allowlist = list(secret_scan.ALLOWLIST.items())
    row: dict[str, Any] = {
        "worktree_waiver_count": len(allowlist),
        "waiver": None,
        "synthetic_positive_control_generator_present": "secrets.token_hex(8)" in (root / "scripts/privacy_comparison_path.py").read_text(),
        "full_history_scan_rerun_by_this_audit": "no",
        "what": "Narrow means one credential shape at one content-addressed path and one match digest. Occurrences inside those exact bytes are counted; the secret-shaped string does not appear in this packet.",
    }
    if len(allowlist) != 1:
        row["narrow"] = False
        return row
    (rule, rel, digest), reason = allowlist[0]
    path = root / rel
    exists = path.is_file()
    content_digest_matches_name = False
    occurrences = 0
    lines: list[int] = []
    if exists:
        data = path.read_bytes()
        content_digest_matches_name = rel.endswith(_sha256_bytes(data) + path.suffix)
        text = data.decode("utf-8", errors="replace")
        pattern = secret_scan.RULES["credential-assignment"]
        for number, line in enumerate(text.splitlines(), start=1):
            for match in pattern.finditer(line):
                secret = match.group("quoted") or match.group("bare") or match.group(0)
                if hashlib.sha256(secret.encode()).hexdigest()[:12] == digest:
                    occurrences += 1
                    lines.append(number)
    row["waiver"] = {
        "rule": rule,
        "path": rel,
        "match_digest": digest,
        "path_exists": exists,
        "path_is_its_own_content_digest": content_digest_matches_name,
        "matching_occurrences_inside_those_bytes": occurrences,
        "lines_inside_those_bytes": lines,
        "reason_mentions_synthetic_positive_control": "synthetic positive-control" in reason and "not a credential" in reason,
        "reason": reason,
    }
    row["narrow"] = bool(
        rule == "credential-assignment"
        and rel.startswith("docs/archive/objects/")
        and exists
        and content_digest_matches_name
        and re.fullmatch(r"[0-9a-f]{12}", digest)
        and occurrences > 0
        and row["synthetic_positive_control_generator_present"]
    )
    return row


def historical_snapshot_fixed_point(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    """The fixed point of the audited historical snapshot commit, independent of the lane head."""
    head = str(found["integration_head"])
    parent = str(found["snapshot_parent"])
    actual_parent = _git(root, "rev-parse", f"{head}^")
    names = set(filter(None, _git(root, "diff", "--name-only", parent, head, "--").splitlines()))
    plan = json.loads(_git_show(root, head, "docs/HF-PUBLISH-PLAN.json"))
    availability = json.loads(_git_show(root, head, "docs/AVAILABILITY.json"))
    exact_four = names == SNAPSHOT_FILES
    fields_match = plan.get("built_from_commit") == parent and availability.get("compared_against_commit") == parent
    return {
        "commit": head,
        "parent": parent,
        "actual_parent": actual_parent,
        "parent_matches_input": actual_parent == parent,
        "changed_files": sorted(names),
        "changed_exactly_the_four_snapshot_files": exact_four,
        "plan_names_parent": plan.get("built_from_commit") == parent,
        "availability_names_parent": availability.get("compared_against_commit") == parent,
        "structural_fixed_point_supported": bool(actual_parent == parent and exact_four and fields_match),
        "what": "This is a byte/composition fixed point of one historical commit. It is not validation-green evidence, not a claim about later lane heads, and not proof that a post-push `--branch` invocation should pass after the remote moved.",
    }


def decision_and_mirror_surface(root: Path) -> dict[str, Any]:
    text = (root / "docs/DECISIONS.md").read_text()
    # The mirror transparency sentence is in the wave-20 worker decision that introduced the
    # mirror/provenance control (D278), not necessarily in the integration composition entry.
    # Requiring it under D282 would manufacture a defect the verifier did not find.
    entries = re.split(r"(?=^## D\d+ )", text, flags=re.MULTILINE)
    transparent = any("every bare mirror" in entry and "bytes or refs they had" in entry for entry in entries)
    future_dates = {
        "D272_header_2026_12_08": "## D272 " in text and "(2026-12-08 UTC)" in text.split("## D272 ", 1)[1].split("\n## ", 1)[0],
        "D278_header_2026_12_07": "## D278 " in text and "(2026-12-07 UTC)" in text.split("## D278 ", 1)[1].split("\n## ", 1)[0],
    }
    return {
        "mirror_debt_transparently_carried_in_decisions": transparent,
        "decision_date_defects_still_present": future_dates,
        "what": "The audit does not mutate or re-observe any shared bare mirror. It checks whether the repository hides the debt. Transparency is not synchronization: the mirror remains operator/integration debt.",
    }


def owner_boundaries(root: Path) -> dict[str, Any]:
    dossier = _load_json(root, "docs/OWNER-DECISION-DOSSIER.json")
    packet = _load_json(root, "docs/observations/held-run-owner-packet/packet.json")
    rehearsal = _load_json(root, "docs/observations/held-run-owner-packet/history-rehearsal.json")
    questions = dossier.get("questions") or {}
    states = {key: str((value.get("current_facts") or {}).get("decision_status") or value.get("state")) for key, value in questions.items()}
    open_states = {key: value for key, value in states.items() if "NOT DECIDED" in value or value.startswith("open")}
    deletion_state = states.get("waiver-branch-deletion", "")
    deletion_recorded = deletion_state.startswith("recorded: post_delete is present")
    pre_delete_shape = len(open_states) == len(states) and bool(states)
    post_delete_shape = deletion_recorded and len(open_states) == len(states) - 1 and "waiver-branch-deletion" not in open_states
    return {
        "owner_dossier_decided": dossier.get("decided"),
        "question_states": states,
        "questions_open_or_not_decided": sorted(open_states),
        "all_questions_open_or_not_decided": pre_delete_shape,
        "waiver_branch_deletion_recorded_postdelete": deletion_recorded,
        "owner_question_shape": "pre-delete" if pre_delete_shape else ("post-delete-recorded" if post_delete_shape else "invalid"),
        "held_packet_decision_status": (packet.get("decision") or {}).get("status"),
        "held_rehearsal_decision": rehearsal.get("decision"),
        "held_boundaries_intact": bool(
            dossier.get("decided") == "no"
            and (pre_delete_shape or post_delete_shape)
            and (packet.get("decision") or {}).get("status") == "NOT DECIDED"
            and rehearsal.get("decision") == "NOT DECIDED"
        ),
        "what": "The audit verifies boundaries; it does not evaluate which owner answer would be right. In the hypothetical post-removal tree the branch-deletion question is a recorded operational act, while the waiver-rule and held-run questions must remain undecided.",
    }


def frozen_input_surface(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    base = str(found["base_commit"])
    head = str(found["integration_head"])
    diff = _git(root, "diff", "--name-only", f"{base}..{head}", "--", *FROZEN_PATHS)
    changed = sorted(filter(None, diff.splitlines()))
    return {
        "base_commit": base,
        "integration_head": head,
        "frozen_paths_changed_in_integration_range": changed,
        "frozen_inputs_unchanged": not changed,
        "what": "A diff check over the audited integration range, not a rerun of every frozen-content control.",
    }


def cascade_checks(root: Path) -> dict[str, Any]:
    """Focused offline currency checks whose refusal is the verifier's operational cascade."""
    commands = {
        "postdelete_rehearsal_currency": ["scripts/history_waiver_followup.py", "check"],
        "runbook_rehearsal_currency": ["scripts/history_waiver_owner.py", "check"],
        "owner_dossier_currency": ["scripts/owner_decision_dossier.py", "--check"],
        "strict_red_ledger": ["scripts/ci_red_history.py", "--check", "--strict"],
    }
    rows = {}
    for key, command in commands.items():
        done = subprocess.run([sys.executable, *command], cwd=root, capture_output=True, text=True, check=False)
        output = (done.stdout + "\n" + done.stderr).strip()
        rows[key] = {
            "exit_code": done.returncode,
            "passes": done.returncode == 0,
            # Categories only, not the full volatile message: adding the next decision entry must not
            # make this audit impossible to fix-point, while the pass/fail state remains exact.
            "refusal_mentions_rehearsal_or_retake": bool(re.search(r"rehears|retake|ledger|not what the evidence gives", output, re.IGNORECASE)),
        }
    return {
        "checks": rows,
        "operational_cascade_still_open": any(not row["passes"] for row in rows.values()),
        "what": "These are lightweight currency checks only. Passing them would not perform the heavyweight rehearsals they demand; failing them here corroborates the cascade half of the verifier's classification.",
    }


def report_boundary_surface(found: dict[str, Any]) -> dict[str, Any]:
    report = found.get("integration_report") or {}
    checks = found.get("independent_positive_checks") or {}
    return {
        "integration_report_sha256": report.get("sha256"),
        "draft": report.get("draft"),
        "final_run_status_when_written": report.get("final_run_status_when_written"),
        "final_run_no_conclusion_claimed": report.get("final_run_no_conclusion_claimed"),
        "draft_boundary_intact_in_input": bool(report.get("draft") and report.get("final_run_status_when_written") == "in_progress" and report.get("final_run_no_conclusion_claimed")),
        "independent_positive_checks_carried": checks,
        "what": "The input pins a draft report. A true intermediate claim is not a final-head claim; completed later evidence can supersede an honestly time-bound in-progress sentence without making the original report dishonest.",
    }


def build(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    if problems:
        raise AuditError("; ".join(problems))
    red = red_tail_evidence(root, found)
    composition = composition_surface(root)
    boundary = boundary_surface(root)
    archive = archive_surface(root)
    waiver = secret_waiver_surface(root)
    snapshot = historical_snapshot_fixed_point(root, found)
    mirror = decision_and_mirror_surface(root)
    owners = owner_boundaries(root)
    frozen = frozen_input_surface(root, found)
    cascade = cascade_checks(root)
    report = report_boundary_surface(found)
    open_items = []
    if boundary["retake_incomplete"]:
        open_items.append("B2:registered-boundary-downstream-evidence-stale")
    if not composition["b3_composition_repaired"]:
        open_items.append("B3:negative-evidence-composition-incomplete")
    if red["red_evidence_owed"] or cascade["operational_cascade_still_open"]:
        open_items.append("B4:red-tail-and-operational-cascade-incomplete")
    if any(mirror["decision_date_defects_still_present"].values()):
        open_items.append("N2:wave20-decision-date-defects-still-present")
    return {
        "schema": SCHEMA,
        "what": "Hostile procedural audit of the wave-20 integration verifier at the pinned needs-fix report. It separates corroborated substantive defects from cascade currency and records which smallest corrections this lane made; it is not a close verdict.",
        "input": {
            "file": INPUT,
            "source_sha256": found["source"]["sha256"],
            "source_bytes": found["source"]["bytes"],
            "integration_report_sha256": found["integration_report"]["sha256"],
            "base_commit": found["base_commit"],
            "integration_head": found["integration_head"],
            "verdict": found["verdict"],
        },
        "failure_classification": {
            "verifier_final_validate_summary": found["final_validate_summary"],
            "verifier_substantive_or_generated_provenance_failures": found["failure_classification"]["substantive_or_generated_provenance"],
            "verifier_operational_cascade_or_currency_failures": found["failure_classification"]["operational_cascade_or_currency"],
            "test_files": found["failure_classification"]["test_files"],
            "challenge_result": (
                "supported in direction: the pinned wave-20 report was red; in this tree "
                + ("the boundary downstream retake is complete" if not boundary["retake_incomplete"] else "boundary downstream debt remains machine-visible")
                + ", the negative-evidence composition is " + ("repaired" if composition["b3_composition_repaired"] else "still incomplete")
                + ", wave-20 red-run carriage is " + ("incomplete" if red["red_evidence_owed"] else "complete")
                + ", and the operational cascade is " + ("still open" if cascade["operational_cascade_still_open"] else "currently closed")
            ),
        },
        "negative_evidence_composition": composition,
        "registered_boundary_generated_provenance": boundary,
        "red_tail_evidence": red,
        "operational_cascade": cascade,
        "evidence_archive": archive,
        "secret_waiver": waiver,
        "snapshot_fixed_point": snapshot,
        "mirror_and_decision_provenance": mirror,
        "owner_and_held_boundaries": owners,
        "frozen_inputs": frozen,
        "draft_report_boundary": report,
        "open_items": open_items,
        "corrections_implemented_in_this_lane": [
            "the wave-19 negative postdelete evidence is now in the close-chain waiver-owner evidence dependency tuple in the same position as the owner package's own evidence list",
            "the generated markdown half of that negative evidence is explicitly classified in the snapshot-claims control as dated negative evidence rather than a current snapshot observation",
            "the integration-report wording control now recognizes an initially-unfinished run superseded by an exact completion timestamp in the same sentence as historical evidence, while still refusing an unbound unfinished status",
            "the wave-16 close adversarial packet is regenerated so it visibly carries the registered-boundary retake debt instead of retaining a pre-repair green-shaped surface",
        ],
        "not_done_here": [
            "the originating worker lane observed or ledgered no hosted run",
            "the originating worker lane archived no wave-20 report",
            "the originating worker lane reran no mutation-fuzz, survivor or adoption package",
            "the originating worker lane reran no postdelete or runbook rehearsal",
            "the originating worker lane made no owner, held-run, waiver, publication, deposit, tag, pull-request or close decision",
        ],
    }


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def _yesno(value: bool) -> str:
    return "yes" if value else "no"


def render_md(report: dict[str, Any]) -> str:
    composition = report["negative_evidence_composition"]
    boundary = report["registered_boundary_generated_provenance"]
    red = report["red_tail_evidence"]
    archive = report["evidence_archive"]
    waiver = report["secret_waiver"]
    snapshot = report["snapshot_fixed_point"]
    mirror = report["mirror_and_decision_provenance"]
    owners = report["owner_and_held_boundaries"]
    frozen = report["frozen_inputs"]
    cascade = report["operational_cascade"]
    lines = [
        "# Wave-20 integration hostile audit",
        "",
        "Generated by `scripts/w20_integration_audit.py` from the pinned verifier input and committed artifacts.",
        "This packet decides no owner question, closes no wave, archives no report and ledgers no run.",
        "",
        "## Verdict challenge",
        "",
        f"- Verifier verdict carried: `{report['input']['verdict']}` at `{report['input']['integration_head']}`.",
        f"- Final validate census carried from the pinned report: {report['failure_classification']['verifier_final_validate_summary']['failed']} failed, {report['failure_classification']['verifier_final_validate_summary']['passed']} passed, {report['failure_classification']['verifier_final_validate_summary']['skipped']} skipped.",
        f"- Verifier split: {report['failure_classification']['verifier_substantive_or_generated_provenance_failures']} substantive/generated-provenance failures against {report['failure_classification']['verifier_operational_cascade_or_currency_failures']} operational cascade/currency failures.",
        f"- Hostile re-read: {report['failure_classification']['challenge_result']}.",
        "",
        "## Machine-checked surfaces",
        "",
        f"- Negative evidence composed into close-chain owner dependencies: {_yesno(composition['owner_package_and_close_chain_evidence_equal'])}; generated markdown classified: {_yesno(composition['markdown_classified_in_snapshot_claims'])}.",
        f"- Registered-boundary downstream retake incomplete: {_yesno(boundary['retake_incomplete'])}; stale digest artifacts: {len(boundary['artifacts_with_stale_gate_digest'])}; postdelete mutant rows in the committed fuzz report: {boundary['postdelete_negative_evidence_mutant_rows_in_committed_fuzz_report']}.",
        f"- Wave-20 red evidence still owed: {_yesno(red['red_evidence_owed'])}; runs not faithfully carried: {', '.join(str(x) for x in red['runs_not_faithfully_carried']) or 'none'}.",
        f"- Operational cascade still open: {_yesno(cascade['operational_cascade_still_open'])}; check exit codes: " + ", ".join(f"{key}={row['exit_code']}" for key, row in cascade["checks"].items()) + ".",
        f"- Existing evidence-archive check findings: {archive['existing_archive_check_finding_count']}; wave-20 archive objects: {archive['wave20_object_count']} (`{archive['wave20_closure_state']}`).",
    ]
    if waiver.get("waiver"):
        w = waiver["waiver"]
        lines.append(
            f"- Secret waiver narrow: {_yesno(bool(waiver['narrow']))}; one `{w['rule']}` waiver at one content-addressed object and digest `{w['match_digest']}`, with {w['matching_occurrences_inside_those_bytes']} occurrence(s) inside those exact bytes; synthetic-control generator present: {_yesno(bool(waiver['synthetic_positive_control_generator_present']))}."
        )
    else:
        lines.append(f"- Secret waiver narrow: {_yesno(bool(waiver['narrow']))}; the table does not have exactly one waiver.")
    lines += [
        f"- Historical snapshot fixed point structurally supported: {_yesno(snapshot['structural_fixed_point_supported'])}; exactly four snapshot files: {_yesno(snapshot['changed_exactly_the_four_snapshot_files'])}. This is not validation-green evidence.",
        f"- Mirror debt transparently carried rather than hidden: {_yesno(mirror['mirror_debt_transparently_carried_in_decisions'])}; wave-20 decision-date defects still present: {_yesno(any(mirror['decision_date_defects_still_present'].values()))}.",
        f"- Owner/held boundaries intact: {_yesno(owners['held_boundaries_intact'])}; dossier decided: `{owners['owner_dossier_decided']}`; held rehearsal decision: `{owners['held_rehearsal_decision']}`.",
        f"- Frozen inputs unchanged over the audited integration range: {_yesno(frozen['frozen_inputs_unchanged'])}.",
        "",
        "## Open items derived from this tree",
        "",
        *[f"- `{item}`" for item in report["open_items"]],
        "",
        "## Corrections implemented in this lane",
        "",
        *[f"- {item}." for item in report["corrections_implemented_in_this_lane"]],
        "",
        "## Not done by the originating worker lane",
        "",
        *[f"- {item}." for item in report["not_done_here"]],
        "",
    ]
    return "\n".join(lines)


def write_fixed_point(root: Path, write: Any = None) -> None:
    """Write twice and require the second generation to move no byte."""
    writer = write or (lambda path: None)

    def once() -> tuple[str, str]:
        report = build(root)
        return render_json(report), render_md(report)

    first = once()
    (root / OUT_JSON).parent.mkdir(parents=True, exist_ok=True)
    (root / OUT_JSON).write_text(first[0])
    (root / OUT_MD).write_text(first[1])
    writer(root)
    second = once()
    if first != second:
        raise AuditError(f"{OUT_JSON} and {OUT_MD} are not a byte fixed point after a second generation")
    (root / OUT_JSON).write_text(second[0])
    (root / OUT_MD).write_text(second[1])


def check(root: Path) -> list[str]:
    report = build(root)
    errors = []
    if not (root / OUT_JSON).is_file() or (root / OUT_JSON).read_text() != render_json(report):
        errors.append(f"{OUT_JSON} is not the current rendering; run `make w20-integration-audit`")
    if not (root / OUT_MD).is_file() or (root / OUT_MD).read_text() != render_md(report):
        errors.append(f"{OUT_MD} is not the current rendering; run `make w20-integration-audit`")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=_ROOT)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.write == args.check:
        parser.error("exactly one of --write or --check is required")
    root = args.root.resolve()
    try:
        if args.write:
            write_fixed_point(root)
            print(f"w20-integration-audit: wrote {OUT_JSON} and {OUT_MD}; the second rewrite moved no byte")
            return 0
        errors = check(root)
    except (AuditError, OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        print(f"w20-integration-audit: ERROR: {exc}", file=sys.stderr)
        return 2
    if errors:
        for error in errors:
            print(f"w20-integration-audit: REFUSING: {error}", file=sys.stderr)
        return 1
    print("w20-integration-audit: current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
