"""One generated dossier of the owner decisions that are still open.

    python3 scripts/owner_decision_dossier.py --write   # write docs/OWNER-DECISION-DOSSIER.{json,md}
    python3 scripts/owner_decision_dossier.py --check   # both files are what the committed evidence gives

The dossier links seven owner questions that otherwise live in separate packets. Six remain open in
the pre-delete tree; the waiver-branch deletion becomes a recorded removal observation after the
cleanup report carries `post_delete`, with restoration still a separate forward owner act:

- which rule reads the history-waiver rehearsal;
- what to do with held CI run 46605091535;
- the paper read no person has recorded;
- the private-content comparison that has not run;
- the Hub upload that is staged and not made;
- the waiver branch deletion that is rehearsed and not made;
- the publication state the availability snapshot observes.

It copies consequences and reversal instructions only from the committed packet, runbook or rehearsal
that owns the question, converts booleans to words, and hashes every byte-pinned evidence file.
`docs/PRIVACY-ABSENCE.json` is instead a positional input: the dossier prints and hashes a small
semantic projection of it, so a close-order retake whose position bytes move but whose privacy-relevant
meaning does not cannot make a fixed point. It decides
nothing, recommends nothing, reads no private path, reads no paper page, uploads nothing, deletes no
branch and writes no decision entry. The output JSON deliberately carries no JSON boolean: the
registered-boundary gate admits booleans in dated `docs/*.json` records only by a list in that gate,
and this dossier needs none.

The evidence files are artifacts, not oracles. A hash proves which bytes this dossier read, not that
the artifact's observation is still true today. Dated observations say when they were taken inside
their own records. One input is deliberately not byte-pinned: `docs/PRIVACY-ABSENCE.json`. The close
rewrites that record after the dossier's other evidence is final; pinning its bytes would make the
dossier, the absence record and the green-candidate validation a hash circle. The positional projection
proves which privacy-relevant meaning was read (presence, comparison, receipt and finding counts), not
which exact absence-record bytes were current. If one semantic field changes, the rebuilt dossier
changes; an unchanged close-order rewrite of the absence record does not.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA = "vernier.owner-decision-consolidation-dossier/1"
RECORD = "docs/OWNER-DECISION-DOSSIER.json"
RENDERED = "docs/OWNER-DECISION-DOSSIER.md"
GENERATED_BY = "python3 scripts/owner_decision_dossier.py --write"
CHECKED_BY = "python3 scripts/owner_decision_dossier.py --check"

WAIVER_PACKET = "docs/WAIVER-OWNER-D149-D211.json"
WAIVER_PACKET_MD = "docs/WAIVER-OWNER-D149-D211.md"
WAIVER_REHEARSAL = "docs/HISTORY-WAIVER-FOLLOWUP.json"
HELD_PACKET = "docs/observations/held-run-owner-packet/packet.json"
HELD_RECEIPT = "docs/observations/held-run-owner-packet/artifact-receipt.json"
HELD_REHEARSAL = "docs/observations/held-run-owner-packet/history-rehearsal.json"
HELD_PACKET_MD = "docs/CI-HELD-RUN-OWNER-PACKET.md"
PAPER_PACKET = "docs/PAPER-PERSON-READ-OWNER-PACKET.json"
PAPER_PACKET_MD = "docs/PAPER-PERSON-READ-OWNER-PACKET.md"
PRIVACY_ABSENCE = "docs/PRIVACY-ABSENCE.json"
PRIVACY_PATH = "docs/PRIVACY-COMPARISON-PATH.json"
PRIVACY_PATH_MD = "docs/PRIVACY-COMPARISON-PATH.md"
HF_PLAN = "docs/HF-PUBLISH-PLAN.json"
HF_PLAN_MD = "docs/HF-PUBLISH-PLAN.md"
HF_CONTINUITY = "docs/HF-PLAN-CONTINUITY.json"
HF_CONTINUITY_MD = "docs/HF-PLAN-CONTINUITY.md"
HF_RUNBOOK = "docs/HF-PUBLISH-RUNBOOK.md"
WAIVER_CLEANUP = "docs/HISTORY-WAIVER-CLEANUP.json"
WAIVER_CLEANUP_MD = "docs/HISTORY-WAIVER-CLEANUP.md"
WAIVER_OWNER_CHECK = "docs/HISTORY-WAIVER-OWNER-CHECK.json"
WAIVER_OWNER_CHECK_MD = "docs/HISTORY-WAIVER-OWNER-CHECK.md"
AVAILABILITY = "docs/AVAILABILITY.json"
AVAILABILITY_MD = "docs/AVAILABILITY.md"

FIXED_EVIDENCE: tuple[tuple[str, str], ...] = (
    (WAIVER_PACKET, "the waiver-rule owner package"),
    (WAIVER_PACKET_MD, "the rendering of the waiver-rule owner package"),
    (WAIVER_REHEARSAL, "the committed post-delete waiver rehearsal record"),
    (HELD_PACKET, "the held-run owner packet"),
    (HELD_RECEIPT, "the dated artifact receipt binding held bytes to GitHub"),
    (HELD_REHEARSAL, "the in-history rehearsal of the held-run dispositions"),
    (HELD_PACKET_MD, "the rendering of the held-run owner packet"),
    (PAPER_PACKET, "the executable packet for the paper read by a person"),
    (PAPER_PACKET_MD, "the rendering of the paper person-read packet"),
    (PRIVACY_PATH, "the synthetic private-comparison transport rehearsal"),
    (PRIVACY_PATH_MD, "the rendering of the privacy-comparison path"),
    (HF_PLAN, "the committed Hub publish plan"),
    (HF_PLAN_MD, "the rendering of the Hub publish plan"),
    (HF_CONTINUITY, "the continuity record over committed publish plans"),
    (HF_CONTINUITY_MD, "the rendering of Hub publish-plan continuity"),
    (HF_RUNBOOK, "the owner's Hub upload and rollback runbook"),
    (WAIVER_CLEANUP, "the waiver cleanup evidence and deletion rehearsal"),
    (WAIVER_CLEANUP_MD, "the waiver branch deletion runbook"),
    (WAIVER_OWNER_CHECK, "the scratch runbook rehearsal for the waiver branch deletion"),
    (WAIVER_OWNER_CHECK_MD, "the rendering of the waiver owner check"),
    (AVAILABILITY, "the dated availability snapshot"),
    (AVAILABILITY_MD, "the rendering of the availability snapshot"),
)


# The dossier reads every artifact above byte for byte. `docs/PRIVACY-ABSENCE.json` is the one
# exception, and the exception is the close-order fixed point B4 exposed: the absence record is
# rewritten late in every close even when its semantic answer is unchanged. Byte-pinning it here
# would make the dossier stale after the absence record and make the absence record behind after
# the dossier. It is therefore read through `privacy_absence_projection` only; a retaken absence
# record with the same meaning leaves this dossier byte-identical, while a changed meaning moves it.
EVIDENCE_PATHS = tuple(rel for rel, _role in FIXED_EVIDENCE)


PROTECTED_PATHS = (
    "docs/PRE-REGISTRATION.md",
    "docs/PREREG-V2.md",
    "docs/PREREG-V2.md.sha256",
    "docs/RUBRIC.md",
    "data/membership/",
    "data/labels/",
)

QUESTION_ORDER = (
    "waiver-rule",
    "held-run",
    "human-paper-read",
    "private-comparison",
    "hub-upload",
    "waiver-branch-deletion",
    "publication-state",
)


class DossierError(RuntimeError):
    """Evidence is absent, malformed or no longer says what this dossier depends on."""


def _load(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise DossierError(f"{rel} is missing")
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _yes_no(value: Any) -> str:
    if value is True:
        return "yes"
    if value is False:
        return "no"
    return "not observed"


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _text(value: Any) -> str:
    return json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _has_json_boolean(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, dict):
        return any(_has_json_boolean(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_json_boolean(item) for item in value)
    return False


def _require_phrases(root: Path, rel: str, phrases: tuple[str, ...]) -> None:
    text = re.sub(r"\s+", " ", (root / rel).read_text())
    missing = [phrase for phrase in phrases if re.sub(r"\s+", " ", phrase) not in text]
    if missing:
        raise DossierError(f"{rel} no longer carries required wording: {missing[0]}")


def evidence_files(root: Path) -> list[dict[str, Any]]:
    """SHA-256 and byte count of every byte-pinned artifact, including the rollback observations.

    `PRIVACY_ABSENCE` is intentionally absent here. It is a semantic input to `private_comparison`,
    not a pinned artifact, so the close can rewrite the absence record after this dossier without a
    hash circle.
    """
    entries = [(rel, role) for rel, role in FIXED_EVIDENCE]
    rollback = sorted((root / "docs" / "observations" / "hf-rollback").glob("*.json"))
    for path in rollback:
        rel = path.relative_to(root).as_posix()
        entries.append((rel, "a dated Hub rollback snapshot or dry-run observation"))
    out: list[dict[str, Any]] = []
    for rel, role in entries:
        path = root / rel
        if not path.is_file():
            raise DossierError(f"evidence file {rel} is missing")
        out.append({"file": rel, "role": role, "sha256": _sha256(path), "bytes": path.stat().st_size})
    return out


# --- waiver rule ---------------------------------------------------------------------------------


def waiver_rule(root: Path) -> dict[str, Any]:
    packet = _load(root, WAIVER_PACKET)
    live = next((row for row in packet["runs"] if row.get("source") == WAIVER_REHEARSAL), None)
    if live is None:
        raise DossierError(f"{WAIVER_PACKET} does not read {WAIVER_REHEARSAL}")
    options: dict[str, Any] = {}
    for name in sorted(packet["options"]):
        option = packet["options"][name]
        options[name] = {
            "what_it_is": str(option.get("what_it_is", "")),
            "exact_consequences": _strings(option.get("exact_consequences")),
            "reversal": str(option.get("reversal_path", "")),
        }
    return {
        "title": "Which rule reads the history-waiver rehearsal",
        "state": "open: the package prints NOT DECIDED",
        "owner_evidence": WAIVER_PACKET,
        "current_facts": {
            "question": str(packet["question"]),
            "decided": str(packet["decided"]),
            "rule_in_checkout": str(packet["the_rule_in_this_checkout"]["name"]),
            "rule_authority": str(packet["the_rule_in_this_checkout"]["whose"]),
            "committed_rehearsal_reading_under_d149": str(live["readings"]["d149-equality"]),
            "committed_rehearsal_reading_under_d211": str(live["readings"]["d211-conditional-baseline"]),
            "committed_rehearsal_baseline_source": str(live["baseline"]["source"]),
            "full_rehearsals_on_file": int(packet["counts"]["full_rehearsals"]),
            "runs_where_the_two_rules_differ": int(packet["counts"]["runs_where_the_two_rules_differ"]),
            "runs_not_decidable_under_d211": int(packet["counts"]["runs_not_decidable_under_d211"]),
        },
        "choices": options,
        "evidence_files": [WAIVER_PACKET, WAIVER_PACKET_MD, WAIVER_REHEARSAL],
    }


# --- held CI run ----------------------------------------------------------------------------------


def held_run(root: Path) -> dict[str, Any]:
    packet = _load(root, HELD_PACKET)
    run = packet["held_runs"][0] if packet.get("held_runs") else "none"
    evidence = (packet.get("evidence") or {}).get(run, {}) if run != "none" else {}
    artifact = evidence.get("artifact") or {}
    choices: dict[str, Any] = {}
    for name in sorted(packet["dispositions"]):
        disposition = packet["dispositions"][name]
        if name == "retain":
            reversal = "nothing to reverse: no file moves and no decision is written"
        elif name == "release":
            reversal = (
                "no one-command rollback is named in the packet; any reversal is a new owner-entered commit "
                "that reverses the file moves and regenerated records, while pushed and archived history stays"
            )
        else:
            reversal = (
                "no one-command rollback is named in the packet; the run's bytes remain in earlier commits, "
                "the archived observation and GitHub's artifact until expiry, so restoration is possible only "
                "as a new owner-entered commit"
            )
        choices[name] = {
            "what_it_is": str(disposition["what"]),
            "exact_consequences": {
                "files_that_change": _strings(disposition.get("files_that_change")),
                "gate_exit_code": int(disposition["gate_exit_code"]),
                "gate_last_line": str(disposition["gate_last_line"]),
                "ends_not_closed": _yes_no(disposition.get("ends_not_closed")),
                "held_after": _strings(disposition.get("held_after")),
                "admitted_after": _strings(disposition.get("admitted_after")),
                "what_remains_of_the_run": str(disposition.get("what_remains_of_the_run", "not applicable")),
            },
            "reversal": reversal,
        }
    return {
        "title": "What to do with held CI run 46605091535",
        "state": "open: the packet prints NOT DECIDED",
        "owner_evidence": HELD_PACKET,
        "current_facts": {
            "decision_status": str(packet["decision"]["status"]),
            "decision_owner": str(packet["decision"]["whose"]),
            "held_runs": _strings(packet.get("held_runs")),
            "evidence_whole": _yes_no(packet.get("evidence_whole")),
            "commit": str(evidence.get("commit", "not observed")),
            "machine": str(evidence.get("machine", "not observed")),
            "runner_reported_result": str(evidence.get("verdict", "not observed")),
            "artifact_digest": str(artifact.get("digest", "not observed")),
            "artifact_expires_at": str(artifact.get("expires_at", "not observed")),
            "artifact_fetched_utc": str(artifact.get("fetched_utc", "not observed")),
            "held_file_sha256": {str(k): str(v) for k, v in sorted((evidence.get("files") or {}).items())},
        },
        "choices": choices,
        "evidence_files": [HELD_PACKET, HELD_RECEIPT, HELD_REHEARSAL, HELD_PACKET_MD],
    }


# --- paper read by a person -----------------------------------------------------------------------


def human_paper_read(root: Path) -> dict[str, Any]:
    packet = _load(root, PAPER_PACKET)
    separation = packet["separation"]
    candidate = packet["candidate"]
    full_steps = _strings(packet["owner_execution"]["after_reading"])
    rollback_steps = _strings(packet["rollback"]["steps"])
    return {
        "title": "The paper read no person has recorded",
        "state": "open: no person attestation is in the ledger",
        "owner_evidence": PAPER_PACKET,
        "current_facts": {
            "candidate_commit": str(candidate["commit"]),
            "candidate_record_state": str(candidate["record_state"]),
            "pdf_file": str(candidate["pdf_file"]),
            "pdf_sha256": str(candidate["pdf_sha256"]),
            "pages": int(candidate["pages"]),
            "page_read_entry_named_by_record": str(candidate["page_read_entry_named_by_record"]),
            "program_pages_read": len(separation["program_pages_read_at_reading_size"]),
            "person_pages_read": len(separation["person_pages_read_at_reading_size"]),
            "person_pages_still_required": len(separation["person_pages_still_required"]),
            "attestations_in_ledger": int(separation["attestations_in_ledger"]),
            "person_read_state": str(separation["person_read_state"]),
            "negative_controls_observed": sorted({str(c["observed"]) for c in packet["negative_controls"]}),
        },
        "choices": {
            "record-the-full-read": {
                "what_it_is": "the named person reads every page of exactly the candidate PDF and writes the dated entry and attestation the packet validates",
                "exact_consequences": full_steps,
                "reversal": rollback_steps,
                "rollback_acceptance": str(packet["rollback"]["acceptance"]),
            },
            "leave-the-debt-open": {
                "what_it_is": "no attestation is written; the person column remains empty and program reads are not credit",
                "exact_consequences": [
                    f"{len(separation['person_pages_still_required'])} pages remain in person_pages_still_required",
                    str(packet["separation"]["rule"]),
                ],
                "reversal": "nothing to reverse: no ledger object was added",
            },
        },
        "evidence_files": [PAPER_PACKET, PAPER_PACKET_MD],
    }


# --- private-content comparison -------------------------------------------------------------------


def privacy_absence_projection(absence: dict[str, Any]) -> dict[str, Any]:
    """The semantic part of the positional absence record this dossier depends on.

    Commit ids, timestamps, machine provenance and search-position details deliberately stay out:
    they move on every close-order retake without changing the owner-visible answer. The counts are
    part of the answer because a changed search result must move the dossier.
    """
    return {
        "private_present_in_this_clone": _yes_no(absence["private"]["present"]),
        "comparison_ran": _yes_no(absence["private"]["comparison_ran"]),
        "receipt_in_tree": _yes_no(absence.get("receipt_in_tree")),
        "canary_findings": int(absence["findings"]["canary"]),
        "gate_findings": int(absence["findings"]["gate"]),
    }


def positional_inputs(root: Path) -> list[dict[str, Any]]:
    """Inputs read semantically rather than byte-pinned, with the projection hashed instead."""
    absence = _load(root, PRIVACY_ABSENCE)
    projection = privacy_absence_projection(absence)
    encoded = json.dumps(projection, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return [
        {
            "file": PRIVACY_ABSENCE,
            "role": "the close-order privacy absence position, read by meaning rather than pinned by bytes",
            "projection": projection,
            "projection_sha256": hashlib.sha256(encoded.encode()).hexdigest(),
            "why_not_byte_hashed": (
                "the close retakes the absence record after the dossier's other inputs; pinning its bytes would "
                "make the dossier and the absence record stale in a circle even when this meaning did not change"
            ),
        }
    ]


def private_comparison(root: Path) -> dict[str, Any]:
    absence_projection = privacy_absence_projection(_load(root, PRIVACY_ABSENCE))
    path = _load(root, PRIVACY_PATH)
    document_orders = []
    for row in path["document_order_reading"]:
        document_orders.append(
            {
                "order": str(row["order"]),
                "exact_consequence": str(row["meaning"]),
                "observed_in_the_synthetic_rehearsal": str(row["observed"]),
                "reversal": "nothing is reversed inside the receipt path; the order is chosen before the real receipt is taken",
            }
        )
    return {
        "title": "The private-content comparison that has not run",
        "state": "open: no real comparison or receipt exists in this clone",
        "owner_evidence": PRIVACY_PATH,
        "current_facts": {
            **absence_projection,
            "synthetic_rehearsals_held": int(path["counts"]["held"]),
            "synthetic_rehearsals_failed": int(path["counts"]["failed"]),
            "what_the_rehearsal_is_not": str(path["limits"][0]),
        },
        "publication_boundary": _strings(path.get("attestation_boundary")),
        "safe_path": [
            {"stage": str(row["stage"]), "action": str(row["action"]), "boundary": str(row["boundary"])}
            for row in path["rehearsed_safe_path"]
        ],
        "choices": {
            "choose-a-document-order-before-a-real-receipt": {
                "what_it_is": "the owner chooses which ordering of protocol edit and receipt is honest before taking the first real receipt",
                "exact_consequences": document_orders,
                "reversal": "not applicable in the current tree: no real receipt exists to withdraw",
            },
            "leave-the-comparison-unrun": {
                "what_it_is": "no private content is read or compared; the absence record remains only an absence record",
                "exact_consequences": [
                    "comparison_ran stays no in the absence record",
                    "publication cannot claim a true private-content comparison on this evidence",
                ],
                "reversal": "nothing to reverse: no receipt or comparison artifact was created",
            },
        },
        "evidence_files": [PRIVACY_PATH, PRIVACY_PATH_MD],
        "positional_inputs": [PRIVACY_ABSENCE],
    }


# --- Hub upload -----------------------------------------------------------------------------------


def _actions_summary(target: dict[str, Any]) -> dict[str, Any]:
    actions = target.get("actions") or {}
    return {
        "add": _strings(actions.get("add")),
        "update": _strings(actions.get("update")),
        "delete": _strings(actions.get("delete")),
        "keep_count": len(actions.get("keep") or []),
        "unchanged_count": len(actions.get("unchanged") or []),
        "check_errors": _strings(target.get("check_errors")),
        "hub_revision": str(target.get("hub_revision", "not observed")),
    }


def hub_upload(root: Path) -> dict[str, Any]:
    plan = _load(root, HF_PLAN)
    continuity = _load(root, HF_CONTINUITY)
    required = (
        "A commit is readable by anyone when the Hub accepts it.",
        "An upload adds a commit. It removes none.",
        "It is a further commit. What the upload published stays readable at the revision the upload created.",
        "It refuses to restore a file that carries the retracted manipulation ECE unless",
    )
    _require_phrases(root, HF_RUNBOOK, required)
    targets = {name: _actions_summary(plan["targets"][name]) for name in sorted(plan["targets"])}
    commits = [
        {
            "target": str(row["target"]),
            "repo_type": str(row["repo_type"]),
            "repo_id": str(row["repo_id"]),
            "parent_commit": str(row["parent_commit"]),
            "add_count": len(row.get("add") or []),
            "delete_count": len(row.get("delete") or []),
            "commit_message": str(row["commit_message"]),
        }
        for row in plan.get("commits", [])
    ]
    return {
        "title": "The staged Hub upload",
        "state": "open: the plan is a dry run and uploaded is no",
        "owner_evidence": HF_PLAN,
        "current_facts": {
            "uploaded": _yes_no(plan.get("uploaded")),
            "credential_present_when_planned": _yes_no(plan.get("credential_present")),
            "observed_at": str(plan["observed_at"]),
            "built_from_commit": str(plan["built_from_commit"]),
            "package_digest": str(plan["package_digest"]),
            "repo_card_digest": str(plan["repo_card_digest"]),
            "plans_recording_an_upload": len(continuity["dry_run"]["plans_recording_an_upload"]),
            "commits_the_plan_would_send": commits,
        },
        "exact_consequences_of_upload": {
            "targets": targets,
            "public_visibility": [
                "a commit is readable by anyone when the Hub accepts it; there is no draft or Hub-side review step",
                "the upload adds commits and removes none; replaced or deleted files remain readable at the revisions that held them",
                "the retracted manipulation ECE leaves each head that serves it but is not erased from Hub history",
            ],
            "partial_upload": "the commits are not one transaction; a commit the Hub refuses leaves earlier accepted commits published",
        },
        "choices": {
            "upload-the-committed-package": {
                "what_it_is": "the owner runs the runbook's credentialed upload step after the offline package, rollback snapshot and preflight all agree",
                "exact_consequences": [
                    f"{len(commits)} commit(s) listed in the plan are sent, each to the parent revision the plan names",
                    "the dataset and Space heads change; the model has no commit because its actions are empty",
                    "docs/HF-PUBLISH-PLAN.{json,md}, continuity and availability must be retaken and committed afterwards",
                ],
                "reversal": [
                    "the rollback is a further commit from the pre-upload snapshot, not a deletion of the upload commit",
                    "what the upload published stays readable at the revision the upload created",
                    "the rollback refuses to restore a file carrying the retracted manipulation ECE unless that refusal is explicitly overridden",
                    "fixing forward is a corrected tree, a retaken plan and another upload",
                ],
            },
            "do-not-upload": {
                "what_it_is": "the package remains staged and no Hub head changes",
                "exact_consequences": [
                    "the dataset, model and Space continue to serve the bytes the availability snapshot observed",
                    "the Space continues to serve the retracted manipulation ECE until some other change removes it",
                ],
                "reversal": "nothing to reverse: no upload commit exists",
            },
        },
        "evidence_files": [HF_PLAN, HF_PLAN_MD, HF_CONTINUITY, HF_CONTINUITY_MD, HF_RUNBOOK],
    }


# --- waiver branch deletion -----------------------------------------------------------------------


def _step(rows: list[dict[str, Any]], prefix: str) -> dict[str, Any]:
    for row in rows:
        if str(row.get("step", "")).startswith(prefix):
            return row
    raise DossierError(f"runbook rehearsal lacks step {prefix}")


def waiver_branch_deletion(root: Path) -> dict[str, Any]:
    cleanup = _load(root, WAIVER_CLEANUP)
    owner = _load(root, WAIVER_OWNER_CHECK)
    rehearsal = owner["runbook_rehearsal"]
    steps = rehearsal["steps"]
    delete_step = _step(steps, "step 3 as printed")
    removal_step = _step(steps, "step 4 as printed")
    after_five = _step(steps, "postdelete, called after step 5")
    restore_step = _step(steps, '"Putting the branch back"')
    refs = (cleanup.get("remote_observation") or {}).get("refs_reaching_a_waived_blob") or []
    changed = _strings((removal_step.get("observed") or {}).get("changed"))
    post = cleanup.get("post_delete")
    facts = {
        "branch_still_reaching_the_blob": _strings([str(row["ref"]) for row in refs]),
        "branch_tip": _strings([str(row["tip"]) for row in refs]),
        "post_delete_record": "present" if post is not None else "none",
        "preflight_record": "present" if owner.get("preflight") is not None else "none",
        "waived_blob": str(cleanup["clone"]["waivers"][0]["blob"]),
        "waived_blob_sha256": str(cleanup["clone"]["waivers"][0]["waiver"]["blob_sha256"]),
        "runbook_sha256": str(rehearsal["runbook_sha256"]),
        "removal_inputs_sha256": str(rehearsal["removal_inputs_sha256"]),
        "scratch_run_observed_at": str(rehearsal["observed_at"]),
    }
    pre_choices = {
        "delete-the-branch-and-remove-the-waiver": {
            "what_it_is": "the owner runs the rehearsed runbook: preflight, recovery bundle, leased remote deletion, removal edit, scan, commit, push and snapshot retakes",
            "exact_consequences": [
                f"in the scratch rehearsal, the deletion step held: {delete_step['expect']}",
                f"the removal edit is rehearsed to change these files: {', '.join(changed)}",
                f"in the scratch rehearsal, the post-step-5 state was: {after_five['expect']}",
                "the dated snapshots are stale after the removal and must be retaken in the close order",
            ],
            "reversal": [
                "the recovery bundle is made before deletion and the rehearsed way back is:",
                *_strings(rehearsal["commands"]["restore"]),
                str(restore_step["expect"]),
                "restoring the branch makes the strict scan refuse the blob again unless the waiver table is also restored by a new commit",
            ],
        },
        "leave-the-branch-in-place": {
            "what_it_is": "no remote ref is deleted and the waiver remains necessary to the history scan",
            "exact_consequences": [
                "the single remote ref reaching the waived blob remains the one the cleanup record names",
                "the strict scan continues to need the waiver row while that ref exists",
            ],
            "reversal": "nothing to reverse: no remote deletion or removal edit was made",
        },
    }
    if post is None:
        state = "open: the remote observation still names the branch and post_delete is empty"
        choices = pre_choices
    else:
        facts["post_delete_decision"] = str(post.get("decision", "not observed"))
        facts["post_delete_observed_at"] = str(post.get("observed_at", "not observed"))
        state = (
            "recorded: post_delete is present in the cleanup report, so the deletion and removal step is no longer open in this tree; "
            "restoring the branch remains a separate forward owner act"
        )
        choices = {
            "leave-the-removal-in-place": {
                "what_it_is": "no ref is restored and the empty waiver table remains the state of the scan",
                "exact_consequences": [
                    f"the cleanup report keeps the post-delete observation recorded as {post.get('decision', 'not observed')}",
                    "the strict history scan continues without the waived row while no restored ref reaches the blob",
                    "the dated snapshots and close records still have to be retaken in their own order",
                ],
                "reversal": "nothing to reverse in this choice: no restore ref or waiver-table commit is written",
            },
            "restore-the-branch-and-waiver": {
                "what_it_is": "a new owner act puts the branch back from the recovery bundle or another clone and restores the waiver row by a new commit",
                "exact_consequences": [
                    "the strict scan refuses the blob again until the waiver table is restored",
                    "the post-delete observation remains in history; restoration does not erase it",
                    "the rehearsal's way back is copied here as evidence, not as permission:",
                    *_strings(rehearsal["commands"]["restore"]),
                ],
                "reversal": "the restoration itself is forward-only in the evidence; removing the branch again would be another owner deletion under the runbook, not a rewrite",
            },
        }
    return {
        "title": "The waiver branch deletion",
        "state": state,
        "owner_evidence": WAIVER_OWNER_CHECK,
        "current_facts": facts,
        "choices": choices,
        "evidence_files": [WAIVER_CLEANUP, WAIVER_CLEANUP_MD, WAIVER_OWNER_CHECK, WAIVER_OWNER_CHECK_MD],
    }


# --- publication state ----------------------------------------------------------------------------


def publication_state(root: Path) -> dict[str, Any]:
    availability = _load(root, AVAILABILITY)
    release = availability["release"]
    return {
        "title": "The publication and availability state",
        "state": "open as an owner decision: the evidence records mismatches and no correcting act",
        "owner_evidence": AVAILABILITY,
        "current_facts": {
            "observed_at": str(availability["observed_at"]),
            "compared_against_commit": str(availability["compared_against_commit"]),
            "citation_version": str(release["citation_version"]),
            "citation_doi": str(release["citation_doi"]),
            "citation_version_is_deposited": _yes_no(release["citation_version_is_deposited"]),
            "concept_doi_resolves_to_version": str(release["concept_doi_resolves_to_version"]),
            "latest_deposited_version": str(release["latest_deposited_version"]),
            "version_tag_on_github": _yes_no(release["version_tag_on_github"]),
            "version_tag_has_uploaded_assets": _yes_no(release["version_tag_has_uploaded_assets"]),
            "main_contains_version_tag": _yes_no(release["main_contains_version_tag"]),
            "prereg_v2_tag_on_github": _yes_no(release["prereg_v2_tag_on_github"]),
            "hub_dataset_card_is_repo_card": _yes_no(release["hub_dataset_card_is_repo_card"]),
            "hub_space_stats_is_repo_stats": _yes_no(release["hub_space_stats_is_repo_stats"]),
            "hub_space_serves_retracted_manipulation_ece": _yes_no(release["hub_space_serves_retracted_manipulation_ece"]),
        },
        "exact_consequences_if_left_as_observed": [
            "citation metadata names paper-v2.1 while the concept DOI resolves to paper-v2.0",
            "paper-v2.1 has a GitHub tag in the snapshot but no uploaded release assets and no deposit",
            "the prereg-v2 tag is not observed on GitHub",
            "Hub copies differ from this repository and the Space serves the retracted manipulation ECE",
        ],
        "choices": {
            "leave-publication-as-observed": {
                "what_it_is": "no deposit, release asset, tag operation or Hub upload is made",
                "exact_consequences": [
                    "the mismatch between the cited version and the deposited version remains",
                    "the availability snapshot remains a dated observation, not a correction",
                ],
                "reversal": "nothing to reverse: no publication action was taken",
            },
            "change-publication-state": {
                "what_it_is": "one or more separate owner acts: deposit, release asset, tag visibility correction or Hub upload; this dossier does not choose among them",
                "exact_consequences": [
                    "the availability snapshot is stale immediately after the act and must be retaken before it describes the tree",
                    "external publication acts are forward-only in this evidence: the dossier finds no artifact that erases a Zenodo deposit, a GitHub release object or a Hub revision",
                ],
                "reversal": "no reversal mechanism is established by the evidence files; correction would be a new forward act with its own dated entry",
            },
        },
        "evidence_files": [AVAILABILITY, AVAILABILITY_MD],
    }


# --- links and checks -----------------------------------------------------------------------------


def dependency_links() -> list[dict[str, str]]:
    """The links the seven evidence sets support. Absence of a dependency is stated as such."""
    return [
        {
            "link": "waiver-rule -> waiver-branch-deletion",
            "kind": "direct ordering dependency",
            "reading": "the same post-delete rehearsal is the evidence for the deletion path and the object the two waiver rules read differently",
            "exact_consequence": "affirming D211 leaves the committed rehearsal accepted; restoring D149 makes that record fail the restored equality and unwinds the close that would use it",
            "evidence": f"{WAIVER_PACKET}; {WAIVER_OWNER_CHECK}",
        },
        {
            "link": "waiver-branch-deletion -> publication-state",
            "kind": "retake dependency",
            "reading": "the deletion rehearsal's own postdelete step says the dated snapshots are stale after the removal",
            "exact_consequence": "after a real deletion the availability and Hub-plan evidence in this dossier no longer describes the tree until retaken",
            "evidence": WAIVER_OWNER_CHECK,
        },
        {
            "link": "private-comparison -> publication-state",
            "kind": "publication boundary",
            "reading": "the privacy path says publication requires operator attestation at the commit being published, or an explicit owner decision to rely on an unverifiable attestation",
            "exact_consequence": "the availability snapshot can describe what is public, but it is not evidence that private content was compared",
            "evidence": f"{PRIVACY_PATH}; {PRIVACY_ABSENCE}",
        },
        {
            "link": "hub-upload -> publication-state",
            "kind": "direct state dependency",
            "reading": "the upload plan is not uploaded and the availability snapshot independently observes stale Hub bytes",
            "exact_consequence": "uploading changes the public Hub state the next availability snapshot observes; not uploading leaves the differences and the retracted-ECE service as observed",
            "evidence": f"{HF_PLAN}; {AVAILABILITY}",
        },
        {
            "link": "human-paper-read -> publication-state",
            "kind": "coexisting debts, no precedence found",
            "reading": "the person-read packet says no attestation exists while availability says the cited paper version is not deposited",
            "exact_consequence": "the dossier finds no committed rule that makes one act a prerequisite of the other; choosing an order remains an owner decision outside this dossier",
            "evidence": f"{PAPER_PACKET}; {AVAILABILITY}",
        },
        {
            "link": "held-run -> publication-state",
            "kind": "no direct dependency found in the evidence",
            "reading": "the held-run packet prices dispositions of CI evidence and the availability snapshot prices publication state; neither names the other",
            "exact_consequence": "treating the held run as a publication blocker, or as irrelevant to publication, would be a new owner decision rather than a fact this dossier can copy",
            "evidence": f"{HELD_PACKET}; {AVAILABILITY}",
        },
        {
            "link": "waiver-rule -> held-run",
            "kind": "independent owner questions",
            "reading": "both packets print NOT DECIDED, but neither evidence set makes the other's disposition depend on its own",
            "exact_consequence": "deciding one does not decide the other; any sequencing is the owner's, not a dependency established here",
            "evidence": f"{WAIVER_PACKET}; {HELD_PACKET}",
        },
    ]


def consistency_checks(questions: dict[str, Any]) -> list[dict[str, Any]]:
    waiver = questions["waiver-rule"]["current_facts"]
    held = questions["held-run"]["current_facts"]
    paper = questions["human-paper-read"]["current_facts"]
    privacy = questions["private-comparison"]["current_facts"]
    hub = questions["hub-upload"]["current_facts"]
    deletion = questions["waiver-branch-deletion"]["current_facts"]
    publication = questions["publication-state"]["current_facts"]
    rows = [
        (
            "all seven owner questions are present exactly once",
            sorted(questions) == sorted(QUESTION_ORDER),
            "the dossier builder",
            sorted(questions),
        ),
        (
            "the committed waiver rehearsal reads differently under D149 and D211",
            waiver["committed_rehearsal_reading_under_d149"] != waiver["committed_rehearsal_reading_under_d211"],
            WAIVER_PACKET,
            {
                "d149": waiver["committed_rehearsal_reading_under_d149"],
                "d211": waiver["committed_rehearsal_reading_under_d211"],
            },
        ),
        (
            "the held-run evidence is whole and its disposition is still undecided",
            held["evidence_whole"] == "yes" and held["decision_status"] == "NOT DECIDED",
            HELD_PACKET,
            {"evidence_whole": held["evidence_whole"], "decision_status": held["decision_status"]},
        ),
        (
            "no person's paper-read attestation is recorded",
            paper["attestations_in_ledger"] == 0 and paper["person_pages_read"] == 0,
            PAPER_PACKET,
            {"attestations": paper["attestations_in_ledger"], "person_pages": paper["person_pages_read"]},
        ),
        (
            "no real private-content comparison or receipt is present in this clone",
            privacy["comparison_ran"] == "no" and privacy["receipt_in_tree"] == "no",
            PRIVACY_ABSENCE,
            {"comparison_ran": privacy["comparison_ran"], "receipt_in_tree": privacy["receipt_in_tree"]},
        ),
        (
            "no committed Hub publish plan records an upload",
            hub["uploaded"] == "no" and hub["plans_recording_an_upload"] == 0,
            f"{HF_PLAN}; {HF_CONTINUITY}",
            {"uploaded": hub["uploaded"], "plans_recording_an_upload": hub["plans_recording_an_upload"]},
        ),
        (
            (
                "the waiver branch deletion is still not executed in the committed remote observation"
                if deletion["post_delete_record"] == "none"
                else "the recorded post-delete state is represented as recorded rather than still open"
            ),
            (
                bool(deletion["branch_still_reaching_the_blob"]) and deletion["post_delete_record"] == "none"
                if deletion["post_delete_record"] == "none"
                else str(questions["waiver-branch-deletion"]["state"]).startswith("recorded:") and bool(deletion.get("post_delete_decision"))
            ),
            WAIVER_CLEANUP,
            {"refs": deletion["branch_still_reaching_the_blob"], "post_delete": deletion["post_delete_record"]},
        ),
        (
            "the cited paper version is not the deposited version in the availability snapshot",
            publication["citation_version_is_deposited"] == "no"
            and publication["concept_doi_resolves_to_version"] != publication["citation_version"],
            AVAILABILITY,
            {
                "citation_version": publication["citation_version"],
                "deposits_to": publication["concept_doi_resolves_to_version"],
            },
        ),
    ]
    return [
        {"statement": statement, "answer": _yes_no(answer), "read_from": source, "observed": observed}
        for statement, answer, source, observed in rows
    ]


def build(root: Path) -> dict[str, Any]:
    questions = {
        "waiver-rule": waiver_rule(root),
        "held-run": held_run(root),
        "human-paper-read": human_paper_read(root),
        "private-comparison": private_comparison(root),
        "hub-upload": hub_upload(root),
        "waiver-branch-deletion": waiver_branch_deletion(root),
        "publication-state": publication_state(root),
    }
    dossier: dict[str, Any] = {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "what": (
            "one generated consolidation of seven open owner decisions, with exact consequences, evidence "
            "hashes, links and reversals copied or derived from committed artifacts; procedural evidence only"
        ),
        "decided": "no",
        "questions": questions,
        "dependency_links": dependency_links(),
        "consistency_checks": consistency_checks(questions),
        "evidence": evidence_files(root),
        "positional_inputs": positional_inputs(root),
        "semantic_inputs_not_byte_pinned": [
            {
                "file": PRIVACY_ABSENCE,
                "fields_read": ["private.present", "private.comparison_ran", "receipt_in_tree", "findings.canary", "findings.gate"],
                "why_not_byte_pinned": "the close rewrites the absence record after the dossier; pinning its bytes would make the green-candidate order circular",
            }
        ],
        "protected_paths_not_read_or_written": list(PROTECTED_PATHS),
        "limits": [
            "a hash binds this dossier to the byte-pinned evidence it read; it does not refresh a dated network observation",
            "the privacy absence record is a positional input read through its printed semantic projection, not byte-pinned, so a close-order retake with unchanged meaning does not create a fixed point",
            "the dossier does not decide precedence where the evidence sets do not state one",
            "no private content, paper page, credential, Hub API or remote branch operation is read or performed here",
            "the presence of a reversal path is not permission to rewrite history; every reversal that commits is a new commit",
        ],
    }
    if _has_json_boolean(dossier):
        raise DossierError("internal error: the dossier carries a JSON boolean")
    return dossier


# --- rendering -------------------------------------------------------------------------------------


def _bullet(lines: list[str], items: list[str]) -> None:
    for item in items:
        lines.append(f"- {item}")


def _facts(lines: list[str], facts: dict[str, Any]) -> None:
    for key in sorted(facts):
        value = facts[key]
        if isinstance(value, (list, dict)):
            rendered = json.dumps(value, sort_keys=True, ensure_ascii=False)
        else:
            rendered = str(value)
        lines.append(f"- **{key}**: {rendered}")


def _choice(lines: list[str], name: str, choice: dict[str, Any]) -> None:
    lines.append(f"#### {name}")
    lines.append("")
    lines.append(str(choice.get("what_it_is", "")))
    consequences = choice.get("exact_consequences")
    lines.append("")
    lines.append("Exact consequences:")
    if isinstance(consequences, dict):
        for key in sorted(consequences):
            value = consequences[key]
            if isinstance(value, list):
                lines.append(f"- **{key}**:")
                for item in value:
                    lines.append(f"  - {item}")
            else:
                lines.append(f"- **{key}**: {value}")
    elif isinstance(consequences, list):
        for item in consequences:
            if isinstance(item, dict):
                head = str(item.get("order") or item.get("stage") or item.get("what") or "consequence")
                lines.append(f"- **{head}**:")
                for key in sorted(item):
                    if key in {"order", "stage", "what"}:
                        continue
                    lines.append(f"  - **{key}**: {item[key]}")
            else:
                lines.append(f"- {item}")
    reversal = choice.get("reversal")
    lines.append("")
    lines.append("Reversal:")
    if isinstance(reversal, list):
        _bullet(lines, [str(item) for item in reversal])
    elif reversal is not None:
        lines.append(f"- {reversal}")
    if choice.get("rollback_acceptance"):
        lines.append(f"- acceptance: {choice['rollback_acceptance']}")
    lines.append("")


def render(dossier: dict[str, Any]) -> str:
    lines = [
        "# Owner-decision consolidation dossier",
        "",
        f"Generated by `{GENERATED_BY}`; do not edit. `{RECORD}` is the record form. It hashes and quotes byte-pinned committed evidence; it refreshes no dated observation.",
        "",
        f"`{PRIVACY_ABSENCE}` is a semantic input, not one of the byte-pinned evidence rows: the close rewrites that record after this dossier, and pinning its bytes would make the green-candidate order circular. The dossier still rebuilds from its stable fields, so a real change in presence, comparison, receipt or finding counts moves this dossier.",
        "",
        "**NOT DECIDED.** None of the seven owner questions is decided here, no ordering between them is chosen, and no consequence in this page is permission to act.",
        "",
        "## Consistency checks",
        "",
    ]
    for row in dossier["consistency_checks"]:
        lines.append(f"- {'yes' if row['answer'] == 'yes' else '**no**'} — {row['statement']} (read from `{row['read_from']}`).")
    lines.extend(["", "## The seven questions", ""])
    for name in QUESTION_ORDER:
        question = dossier["questions"][name]
        lines.extend([f"### {name}: {question['title']}", "", f"State: {question['state']}.", "", "Current facts:", ""])
        _facts(lines, question["current_facts"])
        if question.get("publication_boundary"):
            lines.extend(["", "Publication boundary:", ""])
            _bullet(lines, [str(item) for item in question["publication_boundary"]])
        if question.get("exact_consequences_if_left_as_observed"):
            lines.extend(["", "Exact consequences if left as observed:", ""])
            _bullet(lines, [str(item) for item in question["exact_consequences_if_left_as_observed"]])
        if question.get("exact_consequences_of_upload"):
            lines.extend(["", "Exact consequences of upload:", ""])
            upload = question["exact_consequences_of_upload"]
            for target in sorted(upload["targets"]):
                summary = upload["targets"][target]
                lines.append(
                    f"- **{target}**: add {len(summary['add'])}, update {len(summary['update'])}, delete {len(summary['delete'])}; "
                    f"check errors {len(summary['check_errors'])}."
                )
            _bullet(lines, [str(item) for item in upload["public_visibility"]])
            lines.append(f"- {upload['partial_upload']}")
        lines.extend(["", "Choices and reversals:", ""])
        for choice_name in sorted(question["choices"]):
            _choice(lines, choice_name, question["choices"][choice_name])
    lines.extend(["## Links between the questions", ""])
    for link in dossier["dependency_links"]:
        lines.extend(
            [
                f"### {link['link']}",
                "",
                f"- kind: {link['kind']}",
                f"- reading: {link['reading']}",
                f"- exact consequence: {link['exact_consequence']}",
                f"- evidence: `{link['evidence']}`",
                "",
            ]
        )
    lines.extend(["## Positional inputs", ""])
    for entry in dossier["positional_inputs"]:
        lines.extend(
            [
                f"- `{entry['file']}` — {entry['role']}. Projection SHA-256 `{entry['projection_sha256']}`.",
                f"  - projection: `{json.dumps(entry['projection'], sort_keys=True, ensure_ascii=False)}`",
                f"  - why not byte-hashed: {entry['why_not_byte_hashed']}",
            ]
        )
    lines.extend(["", "## Byte-pinned evidence hashes", "", "| file | SHA-256 | bytes | role |", "|---|---|---:|---|"])
    for entry in dossier["evidence"]:
        lines.append(f"| `{entry['file']}` | `{entry['sha256']}` | {entry['bytes']} | {entry['role']} |")
    lines.extend(["", "## Limits", ""])
    _bullet(lines, [str(item) for item in dossier["limits"]])
    lines.extend(
        [
            "",
            "Protected paths are listed in the JSON and are neither read nor written by the generator.",
            "",
            "This dossier decides nothing.",
            "",
        ]
    )
    return "\n".join(lines)


# --- write/check -----------------------------------------------------------------------------------


def write(root: Path) -> None:
    dossier = build(root)
    (root / RECORD).write_text(_text(dossier))
    (root / RENDERED).write_text(render(dossier))


def check(root: Path) -> list[str]:
    problems: list[str] = []
    try:
        dossier = build(root)
    except (DossierError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return [f"the dossier cannot be rebuilt: {exc}"]
    if not (root / RECORD).is_file():
        problems.append(f"{RECORD} is missing")
    elif (root / RECORD).read_text() != _text(dossier):
        problems.append(f"{RECORD} is not what the evidence gives")
    if not (root / RENDERED).is_file():
        problems.append(f"{RENDERED} is missing")
    elif (root / RENDERED).read_text() != render(dossier):
        problems.append(f"{RENDERED} is not the rendering of {RECORD}")
    if dossier.get("decided") != "no":
        problems.append("the dossier does not say decided: no")
    for row in dossier["consistency_checks"]:
        if row["answer"] != "yes":
            problems.append(f"consistency check does not stand: {row['statement']}")
    for entry in dossier["evidence"]:
        path = root / entry["file"]
        if not path.is_file() or _sha256(path) != entry["sha256"]:
            problems.append(f"evidence hash mismatch: {entry['file']}")
    protected = tuple(path if path.endswith("/") else path for path in PROTECTED_PATHS)
    for entry in dossier["evidence"]:
        if any(entry["file"] == p or entry["file"].startswith(p) for p in protected if p.endswith("/")) or entry["file"] in PROTECTED_PATHS:
            problems.append(f"protected path used as evidence: {entry['file']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.write:
        write(root)
        print(f"owner-decision-dossier: wrote {RECORD} and {RENDERED}; NOT DECIDED")
        return 0
    problems = check(root)
    if problems:
        for problem in problems:
            print(f"owner-decision-dossier: {problem}", file=sys.stderr)
        return 1
    print("owner-decision-dossier: the dossier is what the committed evidence gives; every consistency check stands; NOT DECIDED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
