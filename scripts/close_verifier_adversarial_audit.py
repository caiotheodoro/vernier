"""Adversarial audit of the wave-16 close evidence, generated from committed inputs.

The wave-16 independent verifier report is authoritative for this packet. It is not in this
repository, so the committed excerpt `w16-verifier-input.json` pins its path, byte count and
SHA-256, the hosted runs it names, and the blocking findings this audit follows. This script
does not trust the excerpt's prose as a substitute for looking at the tree: each section below
reads the committed artifacts themselves and says whether the tree carries the evidence the
verifier found missing, stale or inconsistent.

    python3 scripts/close_verifier_adversarial_audit.py --write   # rewrite the packet
    python3 scripts/close_verifier_adversarial_audit.py --check   # the committed packet is current

What this is not. It does not run the held-run history rehearsal, the boundary mutation fuzz,
the post-delete rehearsal, hosted-network observation, strict mypy or `make validate`; those are
the close's heavier evidence steps. It does not ledger a red run, decide an owner question,
close the wave, or archive the verifier report byte for byte. A negative section here is not a
verdict on the scientific hypotheses: it is evidence about procedural close claims only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import boundary_adoption_package as adoption  # noqa: E402
import ci_held_owner_packet as held_packet  # noqa: E402
import close_chain  # noqa: E402
import close_verifier_audit_inputs as audit_inputs  # noqa: E402
import owner_decision_dossier as dossier  # noqa: E402

INPUT = audit_inputs.INPUT
OUT_JSON = audit_inputs.OUT_JSON
OUT_MD = audit_inputs.OUT_MD
SCHEMA = "vernier.close-verifier-adversarial-audit/2"
INPUT_SCHEMA = "vernier.close-verifier-adversarial-audit-input/1"
FUZZ = "docs/REGISTERED-BOUNDARY-FUZZ.json"
FUZZ_BASELINE = "docs/REGISTERED-BOUNDARY-FUZZ-BASELINE.json"
FUZZ_RULES_1_22 = "docs/REGISTERED-BOUNDARY-FUZZ-RULES-1-22.json"
CI_RUNS = "docs/CI-RUNS.json"
CI_RED = "docs/CI-RED-HISTORY.json"
HANDOFF = "docs/HANDOFF.md"
DECISIONS = "docs/DECISIONS.md"
PYPROJECT = "pyproject.toml"
EXPECTED_HEAD = "e2aeade1dd323d93c058d0de84d11a562cf87cc1"
EXPECTED_RUNS = {
    47569991540: "724980b4f708adb4871bfb40861de0d93c1d53af",
    47571117296: "a88a8b6eeee6230c1fb38cc8cce66f4e9afda2b9",
    47571313754: EXPECTED_HEAD,
    47559219413: "8b7c9bcdb7c75abea5e3aeb0a386efdf5fbfff47",
}
EXPECTED_FAILURE_GROUPS = {
    "held_run_owner_packet_tests": 6,
    "registered_boundary_fuzz_comparison_tests": 4,
    "boundary_adoption_decision_entry_tests": 1,
    "one_word_boolean_pin_tests": 1,
}
CLOSE_OVERCLAIM_PHRASES = (
    "wave 16 is closed",
    "wave-16 close is complete",
    "the sixteenth integration is closed",
    "all pushed wave-16 heads are green",
)


class AuditError(RuntimeError):
    """The committed input or a required artifact is absent or malformed."""


def _load_json(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise AuditError(f"{rel} is missing")
    loaded = json.loads(path.read_text())
    if not isinstance(loaded, dict):
        raise AuditError(f"{rel} is not a JSON object")
    return loaded


def load_input(root: Path) -> dict[str, Any]:
    found = _load_json(root, INPUT)
    if found.get("schema") != INPUT_SCHEMA:
        raise AuditError(f"{INPUT}: schema is not {INPUT_SCHEMA}")
    return found


def input_problems(found: dict[str, Any]) -> list[str]:
    """Why the committed verifier excerpt cannot be the input to this exact audit."""
    problems: list[str] = []
    source = found.get("source") or {}
    if not re.fullmatch(r"[0-9a-f]{64}", str(source.get("sha256"))):
        problems.append("source.sha256 is not 64 lowercase hex digits")
    if not isinstance(source.get("bytes"), int) or int(source["bytes"]) <= 0:
        problems.append("source.bytes is not a positive integer")
    if found.get("integration_head") != EXPECTED_HEAD:
        problems.append(f"integration_head is {found.get('integration_head')!r}, not {EXPECTED_HEAD}")
    if found.get("verdict") != "needs-fix":
        problems.append(f"verdict is {found.get('verdict')!r}, not needs-fix")
    runs = {int(run.get("id") or 0): str(run.get("head")) for run in found.get("hosted_runs") or []}
    if runs != EXPECTED_RUNS:
        problems.append(f"hosted run/head pairs are {runs}, not the verifier's four")
    for run in found.get("hosted_runs") or []:
        if run.get("conclusion") != "failure" or run.get("validate") != "failure":
            problems.append(f"run {run.get('id')} is not carried as a validate failure")
    if {str(row.get("id")) for row in found.get("blocking_findings") or []} != {"B1", "B2", "B3", "B4"}:
        problems.append("the blocking findings are not B1, B2, B3 and B4")
    if found.get("focused_failure_groups") != EXPECTED_FAILURE_GROUPS:
        problems.append("the focused failure-group counts are not the verifier's")
    typecheck = ((found.get("independent_checks") or {}).get("typecheck") or {})
    if typecheck.get("result") != "Success: no issues found in 334 source files":
        problems.append("the independent strict-typecheck result is not the verifier's")
    close_status = ((found.get("independent_checks") or {}).get("close_chain_status") or {})
    if close_status.get("next_required_phase") != "post-delete-rehearsal" or close_status.get("exit_code") != 2:
        problems.append("the independent close-chain status is not the verifier's")
    return problems


def _run_rows(snapshot: dict[str, Any]) -> dict[int, dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    branches = snapshot.get("branches") or {}
    for branch, record in branches.items():
        for run in record.get("runs") or []:
            try:
                run_id = int(run["id"])
            except (KeyError, TypeError, ValueError):
                continue
            rows.setdefault(run_id, {**run, "branch": branch})
    remote_heads = (snapshot.get("remote_heads") or {}).get("heads") or []
    for head in remote_heads:
        branch = head.get("branch")
        for run in head.get("runs_for_head") or []:
            try:
                run_id = int(run["id"])
            except (KeyError, TypeError, ValueError):
                continue
            row = {**run, "branch": branch}
            if not row.get("head_sha"):
                row["head_sha"] = head.get("head_sha")
            rows.setdefault(run_id, row)
    return rows


def _ledger_rows(ledger: dict[str, Any]) -> dict[int, dict[str, Any]]:
    rows: dict[int, dict[str, Any]] = {}
    for run in ledger.get("red_runs") or []:
        try:
            rows.setdefault(int(run["run_id"]), run)
        except (KeyError, TypeError, ValueError):
            continue
    return rows


def red_run_evidence(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    """Whether the red hosted runs the verifier names are in the real run record and ledger."""
    snapshot = _load_json(root, CI_RUNS)
    ledger = _load_json(root, CI_RED)
    recorded = _run_rows(snapshot)
    ledgered = _ledger_rows(ledger)
    rows = []
    for run in found.get("hosted_runs") or []:
        run_id = int(run["id"])
        seen = recorded.get(run_id)
        red = ledgered.get(run_id)
        rows.append(
            {
                "run_id": run_id,
                "head": run["head"],
                "kind": run.get("kind", "wave-16 integration push"),
                "in_run_record": seen is not None,
                "run_record_status": seen.get("status") if seen else None,
                "run_record_conclusion": seen.get("conclusion") if seen else None,
                "in_red_ledger": red is not None,
                "red_ledger_conclusion": red.get("conclusion") if red else None,
                "faithfully_carried": bool(
                    seen
                    and red
                    and seen.get("status") == "completed"
                    and seen.get("conclusion") == "failure"
                    and seen.get("head_sha") == run["head"]
                    and red.get("conclusion") == "failure"
                    and red.get("head_sha") == run["head"]
                ),
            }
        )
    owed = [row["run_id"] for row in rows if not row["faithfully_carried"]]
    return {
        "runs": rows,
        "red_evidence_owed": bool(owed),
        "runs_not_faithfully_carried": owed,
        "what": "A run is faithfully carried only when the committed run record and the committed append-only red ledger both carry it as a completed failure on the head the verifier names.",
    }


def handoff_honesty(root: Path, red_evidence: dict[str, Any]) -> dict[str, Any]:
    """Small wording controls against an explicit close overclaim in the handoff."""
    text = (root / HANDOFF).read_text()
    lowered = text.lower()
    overclaims = [phrase for phrase in CLOSE_OVERCLAIM_PHRASES if phrase in lowered]
    ci_predates = "**The record predates an integration:**" in text
    archive_predates = "**The archive predates an integration:**" in text
    return {
        "ci_runs_predates_integration_is_visible": ci_predates,
        "evidence_archive_predates_integration_is_visible": archive_predates,
        "overclaim_phrases_found": overclaims,
        "close_overclaim_found": bool(red_evidence["red_evidence_owed"] and overclaims),
        "what": "This is a narrow semantic control, not a proof of honesty: while red close evidence is owed, a small list of explicit close/green claims is refused. An absent `predates` warning is reported as posture, never treated as an overclaim by itself.",
    }


def _mutant_pairs(report: dict[str, Any]) -> list[list[str]]:
    return [[str(mutant["id"]), str(mutant["family"])] for mutant in report.get("mutants") or []]


def _comparison(main: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    main_ids = {str(mutant["id"]) for mutant in main.get("mutants") or []}
    other_ids = {str(mutant["id"]) for mutant in other.get("mutants") or []}
    return {
        "mutant_rows": len(other.get("mutants") or []),
        "same_corpus_in_order": _mutant_pairs(main) == _mutant_pairs(other),
        "ids_missing_from_comparison": len(main_ids - other_ids),
        "ids_only_in_comparison": len(other_ids - main_ids),
        "gate_differs_from_main": other.get("gate_sha256") != main.get("gate_sha256"),
    }


def adoption_provenance_surface(root: Path, report: dict[str, Any]) -> dict[str, Any]:
    """The D246 provenance surface of the committed adoption record, regenerated cheaply.

    The immutable D205 decision entry is history. Whether its paragraph matches the current generated
    paragraph is therefore evidence to disclose, not a freshness test. Freshness is whether the committed
    provenance JSON/Markdown are exactly what the committed adoption record, decision log and input files
    render now, and whether the adoption record's own input digests still match this tree. A malformed or
    missing input is reported as an error row rather than hidden as a match.
    """
    base: dict[str, Any] = {
        "schema": adoption.PROVENANCE_SCHEMA,
        "json_present": (root / adoption.PROVENANCE_JSON).is_file(),
        "markdown_present": (root / adoption.PROVENANCE_MD).is_file(),
        "json_current": False,
        "markdown_current": False,
        "current": False,
        "relation": None,
        "mutant_count_delta": None,
        "historical_mutants": None,
        "current_mutants": None,
        "input_digest_relations": {},
        "input_digests_all_match": False,
        "error": None,
        "semantics": "D246: the historical decision paragraph is immutable; a differs relation is disclosed provenance, not by itself an incomplete retake.",
    }
    try:
        fresh = adoption.build_provenance(root, report)
        fresh_json = adoption.render_provenance_json(fresh)
        fresh_md = adoption.render_provenance_md(fresh)
        json_path = root / adoption.PROVENANCE_JSON
        md_path = root / adoption.PROVENANCE_MD
        json_current = json_path.is_file() and json_path.read_text() == fresh_json
        md_current = md_path.is_file() and md_path.read_text() == fresh_md
        inputs = fresh["adoption_surface"]["input_digests"]
        relations = {str(name): str(row["relation"]) for name, row in sorted(inputs.items())}
        base.update(
            {
                "schema": fresh.get("schema"),
                "json_current": json_current,
                "markdown_current": md_current,
                "current": bool(json_current and md_current),
                "relation": fresh["relation"],
                "mutant_count_delta": fresh["mutant_count_delta"],
                "historical_mutants": fresh["decision_entry"]["figures"]["mutants_run"],
                "current_mutants": fresh["current_figures"]["mutants_run"],
                "input_digest_relations": relations,
                "input_digests_all_match": bool(relations) and all(relation == "matches" for relation in relations.values()),
            }
        )
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        base["error"] = f"{type(exc).__name__}: {exc}"
    return base


def boundary_surfaces(root: Path) -> dict[str, Any]:
    """The corpus consistency of the committed fuzz reports and the D246 adoption provenance."""
    main = _load_json(root, FUZZ)
    baseline = _load_json(root, FUZZ_BASELINE)
    rules = _load_json(root, FUZZ_RULES_1_22)
    report = json.loads((root / adoption.REPORT_JSON).read_text())
    figures = adoption.decision_figures(report)
    count = re.search(r"One run decided (\d+) mutants;", figures)
    provenance = adoption_provenance_surface(root, report)
    out: dict[str, Any] = {
        "main_report": {
            "mutant_rows": len(main.get("mutants") or []),
            "non_control_mutants": main.get("n_mutants"),
            "survivor_rows": len(main.get("survivors") or []),
        },
        "baseline_comparison": _comparison(main, baseline),
        "rules_1_22_comparison": _comparison(main, rules),
        "adoption_figures": {
            "mutants_in_generated_sentence": int(count.group(1)) if count else None,
            "provenance": provenance,
        },
    }
    out["retake_incomplete"] = bool(
        not out["baseline_comparison"]["same_corpus_in_order"]
        or not out["rules_1_22_comparison"]["same_corpus_in_order"]
        or not provenance["current"]
        or not provenance["input_digests_all_match"]
    )
    return out


def held_run_packet(root: Path) -> dict[str, Any]:
    """Freshness and exact input drift of the stored in-history rehearsal, without rerunning it."""
    findings, notes = held_packet.rehearsal_errors(root)
    rehearsal_path = root / held_packet.REHEARSAL
    stored = json.loads(rehearsal_path.read_text()) if rehearsal_path.is_file() else {}
    drift = held_packet.rehearsal_input_drift(root, stored if stored else None)
    keys = [phase.key for phase in close_chain.ORDER]
    positions = {key: index for index, key in enumerate(keys, 1)}
    phase = next((phase for phase in close_chain.ORDER if phase.key == "held-run-history-rehearsal"), None)
    upstream = list(phase.requires) if phase is not None else []
    position = positions.get("held-run-history-rehearsal")
    audit_position = positions.get("close-verifier-adversarial-audit")
    return {
        "rehearsal_present": rehearsal_path.is_file(),
        "rehearsal_commit": stored.get("at_commit"),
        "rehearsal_taken_utc": stored.get("taken_utc"),
        "fresh": not findings,
        "finding_count": len(findings),
        "first_finding": findings[0] if findings else None,
        "input_drift": drift,
        "exact_input_drift_summary": {
            "changed_program_inputs": drift["programs"]["changed"],
            "added_program_inputs": drift["programs"]["added"],
            "removed_program_inputs": drift["programs"]["removed"],
            "changed_report_inputs": drift["report_files"]["changed"],
            "added_report_inputs": drift["report_files"]["added"],
            "removed_report_inputs": drift["report_files"]["removed"],
        },
        "execution_scope": {
            "close_chain_phase_encoded": phase is not None,
            "close_chain_position": position,
            "upstream_rehearsal_preconditions": upstream,
            "after_every_upstream_precondition": bool(position is not None and all(positions.get(key, len(keys) + 1) < position for key in upstream)),
            "before_the_audit_that_reads_it": bool(position is not None and audit_position is not None and position < audit_position),
            "heavy_rehearsal_rerun_by_this_audit": "no",
        },
        "notes": notes,
        "what": "Freshness and drift are the packet's own input digest checks. This audit does not run the multi-clone rehearsal; it reports whether the committed rehearsal is of the bytes here and where the close order permits its retake.",
    }


def owner_dossier_cascade(root: Path) -> dict[str, Any]:
    """Whether the close order cascades inputs of the owner-decision dossier into its final retake."""
    inputs = {rel for rel, _role in dossier.FIXED_EVIDENCE}
    outputs = {dossier.RECORD, dossier.RENDERED}
    represented_as_record = any(output in record.files for record in close_chain.RECORDS for output in outputs)
    dependencies: dict[str, list[str]] = {}
    for record in close_chain.RECORDS:
        overlap = sorted(set(record.files) & inputs)
        if overlap:
            dependencies[record.key] = overlap

    # `Phase.requires` names records, while `Phase.retakes` names the records that phase takes.
    # Inverting that relation gives the close chain's record-level dependency edges without
    # inventing a second ordering model.
    record_requires: dict[str, set[str]] = {}
    for phase in close_chain.ORDER:
        for key in phase.retakes:
            record_requires.setdefault(key, set()).update(phase.requires)

    def dependency_closure(keys: set[str]) -> set[str]:
        closure: set[str] = set()
        pending = list(keys)
        while pending:
            key = pending.pop()
            if key in closure:
                continue
            closure.add(key)
            pending.extend(record_requires.get(key, set()) - closure)
        return closure

    writer_indexes = [index for index, phase in enumerate(close_chain.ORDER) if outputs & set(phase.writes)]
    writer_phases = [close_chain.ORDER[index].key for index in writer_indexes]
    final_phase = close_chain.ORDER[writer_indexes[-1]] if writer_indexes else None
    final_requires = dependency_closure(set(final_phase.requires)) if final_phase is not None else set()
    missing_dependencies = sorted(set(dependencies) - final_requires)
    between_first_and_final: list[str] = []
    phases_after_final: list[str] = []
    if writer_indexes:
        first, final = writer_indexes[0], writer_indexes[-1]
        between_first_and_final = [phase.key for phase in close_chain.ORDER[first + 1 : final] if set(phase.writes) & inputs]
        phases_after_final = [phase.key for phase in close_chain.ORDER[final + 1 :] if set(phase.writes) & inputs]
    return {
        "dossier_outputs": sorted(outputs),
        "represented_as_a_close_chain_record": represented_as_record,
        "close_chain_records_whose_files_the_dossier_reads": dependencies,
        "phases_that_write_the_dossier": writer_phases,
        "final_dossier_phase": final_phase.key if final_phase is not None else None,
        "input_records_in_the_final_dossier_dependency_closure": sorted(set(dependencies) & final_requires),
        "input_records_missing_from_the_final_dossier_dependency_closure": missing_dependencies,
        "input_rewrites_between_the_first_and_final_dossier_writes": between_first_and_final,
        "phases_after_the_final_dossier_that_rewrite_its_inputs": phases_after_final,
        "cascade_gap": bool(not represented_as_record or missing_dependencies or phases_after_final),
        "what": "The held-run rehearsal phase may rewrite the dossier only as scaffold for its two-commit byte restoration; the post-snapshot owner-dossier phase is the final retake. A gap means an input-writing close record is outside that final phase's transitive dependency closure or a later phase can rewrite dossier input evidence after it. Rewrites between the scaffold and the final retake are the reason the final retake exists, not by themselves a gap.",
    }


def typecheck_claim(root: Path, found: dict[str, Any]) -> dict[str, Any]:
    """The strict-typing evidence boundary: verifier-reported, not re-run by this lightweight audit."""
    pyproject = (root / PYPROJECT).read_text()
    makefile = (root / "Makefile").read_text()
    verifier = ((found.get("independent_checks") or {}).get("typecheck") or {})
    return {
        "mypy_strict_declared": bool(re.search(r"(?ms)^\[tool\.mypy\].*?^strict = true$", pyproject)),
        "make_typecheck_covers_src_tests_scripts_cloud": "python3 -m mypy src/vernier tests scripts cloud" in makefile,
        "independent_verifier_result": verifier.get("result"),
        "independent_verifier_scope": verifier.get("scope"),
        "repository_wide_rerun_by_this_audit": "no",
        "overclaim_assessment": "not assessed beyond scope, configuration and the verifier's report; no repository-wide rerun was made",
        "what": "The verifier's strict-typecheck claim is scoped to the pushed head and independently reported there. This audit checks the configuration and carries the scoped claim; it does not rerun repository-wide mypy or turn it into a claim about later trees.",
    }


def build(root: Path) -> dict[str, Any]:
    found = load_input(root)
    problems = input_problems(found)
    if problems:
        raise AuditError("; ".join(problems))
    red = red_run_evidence(root, found)
    boundary = boundary_surfaces(root)
    held = held_run_packet(root)
    cascade = owner_dossier_cascade(root)
    handoff = handoff_honesty(root, red)
    typing = typecheck_claim(root, found)
    open_items = []
    if red["red_evidence_owed"]:
        open_items.append("B1:red-run-evidence-not-carried")
    if held["rehearsal_present"] and not held["fresh"]:
        open_items.append("B2:held-run-history-rehearsal-stale")
    if boundary["retake_incomplete"]:
        open_items.append("B3:registered-boundary-retake-incomplete")
    if cascade["cascade_gap"]:
        open_items.append("B4-cascade:owner-dossier-outside-close-chain")
    return {
        "schema": SCHEMA,
        "what": "Adversarial procedural audit of the wave-16 close evidence. Negative rows mean the close evidence is absent, stale or not cascaded; none is a scientific verdict.",
        "input": {
            "file": INPUT,
            "source_sha256": found["source"]["sha256"],
            "source_bytes": found["source"]["bytes"],
            "integration_head": found["integration_head"],
            "verdict": found["verdict"],
        },
        "close_status": {
            "independent_close_chain": (found.get("independent_checks") or {}).get("close_chain_status"),
            "red_run_evidence": red,
            "handoff_honesty": handoff,
        },
        "held_run_owner_packet": held,
        "registered_boundary": boundary,
        "owner_decision_dossier_cascade": cascade,
        "strict_typecheck_claim": typing,
        "open_items": open_items,
        "decisions": {
            "owner_questions_decided": "none",
            "close_closed_by_this_audit": "no",
            "scientific_verdicts_moved": "none",
        },
    }


def render_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def render_md(report: dict[str, Any]) -> str:
    close_status = report["close_status"]["independent_close_chain"]
    red = report["close_status"]["red_run_evidence"]
    boundary = report["registered_boundary"]
    held = report["held_run_owner_packet"]
    cascade = report["owner_decision_dossier_cascade"]
    typing = report["strict_typecheck_claim"]
    handoff = report["close_status"]["handoff_honesty"]
    provenance = boundary["adoption_figures"]["provenance"]
    provenance_error = f"; error: {provenance['error']}" if provenance["error"] else ""
    lines = [
        "# Adversarial audit of the wave-16 close evidence",
        "",
        f"Generated by `python3 scripts/close_verifier_adversarial_audit.py --write` from `{INPUT}`.",
        "The audit is procedural. It decides no owner question, closes no wave and moves no scientific verdict.",
        "",
        "## Close and red-run evidence",
        "",
        f"- Independent close-chain status in the verifier excerpt: exit {close_status['exit_code']}, "
        f"{close_status['records_not_of_checkout']} records not of the checkout, next `{close_status['next_required_phase']}`.",
        f"- Red evidence owed by the committed run record/ledger: {_yes_no(red['red_evidence_owed'])}.",
        f"- Close overclaim found by the handoff control: {_yes_no(handoff['close_overclaim_found'])} "
        "(yes means red evidence is owed and an explicit close/green claim on the control list is present).",
        f"- Current handoff staleness posture visible in the run-record block / archive block: "
        f"{_yes_no(handoff['ci_runs_predates_integration_is_visible'])} / {_yes_no(handoff['evidence_archive_predates_integration_is_visible'])}.",
        "",
        "| Run | Head | In run record | In red ledger | Faithfully carried |",
        "|---:|---|---|---|---|",
    ]
    for row in red["runs"]:
        lines.append(
            f"| {row['run_id']} | `{row['head'][:12]}` | {_yes_no(row['in_run_record'])} | "
            f"{_yes_no(row['in_red_ledger'])} | {_yes_no(row['faithfully_carried'])} |"
        )
    lines += [
        "",
        "## Focused freshness and consistency challenges",
        "",
        f"- Held-run in-history rehearsal fresh: {_yes_no(held['fresh'])}; findings: {held['finding_count']}.",
        "- Exact held-run rehearsal input drift: changed program input(s) "
        + (", ".join(f"`{path}`" for path in held["exact_input_drift_summary"]["changed_program_inputs"]) or "none")
        + "; changed/added/removed report input(s) "
        + "/".join(
            str(len(held["exact_input_drift_summary"][kind]))
            for kind in ("changed_report_inputs", "added_report_inputs", "removed_report_inputs")
        )
        + ".",
        f"- Held-run retake close-order phase encoded: {_yes_no(held['execution_scope']['close_chain_phase_encoded'])}; "
        f"after upstream precondition(s) {', '.join('`'+key+'`' for key in held['execution_scope']['upstream_rehearsal_preconditions'])}: "
        f"{_yes_no(held['execution_scope']['after_every_upstream_precondition'])}; before the audit that reads it: "
        f"{_yes_no(held['execution_scope']['before_the_audit_that_reads_it'])}; rerun by this audit: no.",
        f"- Boundary baseline corpus same as main report: {_yes_no(boundary['baseline_comparison']['same_corpus_in_order'])}; "
        f"rules-1-22 corpus same: {_yes_no(boundary['rules_1_22_comparison']['same_corpus_in_order'])}.",
        f"- Boundary adoption provenance current: {_yes_no(provenance['current'])}; relation: {provenance['relation']} "
        f"(disclosed immutable-history difference, not itself an incomplete retake); input digests all match: "
        f"{_yes_no(provenance['input_digests_all_match'])}{provenance_error}.",
        f"- Owner-decision dossier is a close-chain record: {_yes_no(cascade['represented_as_a_close_chain_record'])}; "
        f"cascade gap: {_yes_no(cascade['cascade_gap'])}.",
        f"- Strict mypy is declared and the Makefile target covers src/tests/scripts/cloud: "
        f"{_yes_no(typing['mypy_strict_declared'] and typing['make_typecheck_covers_src_tests_scripts_cloud'])}; "
        "the verifier's scoped repository-wide result is carried, not re-run repository-wide here.",
        "",
        "## Open procedural items derived from this tree",
        "",
    ]
    lines += [f"- `{item}`" for item in report["open_items"]] or ["- None."]
    lines += [
        "",
        "## Limits",
        "",
        "- The verifier report itself is not archived byte for byte here; the input pins its digest, byte count, run ids and findings.",
        "- This audit does not run the multi-clone held-run rehearsal, the mutation fuzz comparisons, the post-delete rehearsal, strict mypy, network observation or `make validate`.",
        "- A row becoming green is evidence freshness, not an owner decision and not a close. The real close order still decides what may be retaken and pushed.",
        "- The handoff wording control is narrow. Honest negative wording elsewhere is not proven by these two generated blocks.",
    ]
    return "\n".join(lines) + "\n"


def check(root: Path) -> list[str]:
    report = build(root)
    findings = []
    for rel, fresh in ((OUT_JSON, render_json(report)), (OUT_MD, render_md(report))):
        path = root / rel
        if not path.is_file():
            findings.append(f"{rel} is missing; run `python3 scripts/close_verifier_adversarial_audit.py --write`")
        elif path.read_text() != fresh:
            findings.append(f"{rel} is stale; run `python3 scripts/close_verifier_adversarial_audit.py --write` and read the diff")
    return findings


def write(root: Path) -> None:
    report = build(root)
    for rel, text in ((OUT_JSON, render_json(report)), (OUT_MD, render_md(report))):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def _output_bytes(root: Path) -> tuple[bytes, bytes]:
    return ((root / OUT_JSON).read_bytes(), (root / OUT_MD).read_bytes())


def write_fixed_point(root: Path, write_once: Callable[[Path], None] | None = None) -> None:
    """Regenerate twice and require the second regeneration to move no byte.

    The audit is cheap enough that the fixed point can be proved rather than assumed. This is
    not decorative while the close order retakes it after the red ledger: if a future edit lets
    the packet read its own output, one rewrite can legitimately change the input of the next.
    Two identical consecutive writes are the narrow evidence that regeneration has reached a
    byte fixed point in this tree. The injectable writer exists so tests can attack the control
    with an oscillating writer instead of merely trusting the happy path.
    """
    writer = write if write_once is None else write_once
    writer(root)
    first = _output_bytes(root)
    writer(root)
    second = _output_bytes(root)
    if first != second:
        raise AuditError("two consecutive regenerations differ; the audit packet is not a byte fixed point")
    findings = check(root)
    if findings:
        raise AuditError("the fixed-point write did not leave a current packet: " + "; ".join(findings))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.write:
            write_fixed_point(root)
            print(f"close-verifier-adversarial-audit: wrote {OUT_JSON} and {OUT_MD}; the second rewrite moved no byte")
            return 0
        findings = check(root)
    except AuditError as exc:
        print(f"close-verifier-adversarial-audit: REFUSING, {exc}", file=sys.stderr)
        return 2
    for finding in findings:
        print(f"close-verifier-adversarial-audit: {finding}", file=sys.stderr)
    if findings:
        print(f"close-verifier-adversarial-audit: REFUSING, {len(findings)} finding(s)", file=sys.stderr)
        return 1
    report = build(root)
    print(
        "close-verifier-adversarial-audit: packet current; "
        f"{len(report['open_items'])} open procedural item(s); no owner decision or close claimed"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
