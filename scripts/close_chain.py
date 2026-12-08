"""The whole close of an integration as one ordered table, and a proof that the order has no circle.

`scripts/waiver_rehearsal_chain.py` (D168) orders the waiver's records, the two dated snapshots
and the paper's stamp. `docs/PRIVACY-COMPARE.md` ("The close order") orders the absence record,
the stamp and the run record. `scripts/ci_red_history.py` said the ledger of red runs is written
"once its record is final". Each is right about its own records, and no program held the three
together. The eleventh integration stopped before the chain; its verifier's B1 and B3 list what
was left stale. Reading the three orders against each other gives one contradiction and two
places where a step silently undoes an earlier one:

1. The ledger after the close is a circle. `make ci-record-close` leaves a head whose tree
   may differ from the tree GitHub passed only in the run record, the handoff's status block
   and the stamp's revision line (`ci_record_close.tree_delta_reasons`), and the absence
   record tolerates the same four paths and no other (`privacy_receipt.CLOSE_RESIDUE`). The
   ledger is not one of them. Written after the close it fails `make check-ci-record-close`
   and `make check-privacy-receipt CLOSE=1`; not written, `make check-ci-red-history STRICT=1`
   fails. So the ledger is settled before the absence record, from a run record retaken after
   every pushed head's run has finished, and the close's own retake must add no red run
   (`ledger_settled` asks the offline half of that).
2. A push between the publish plan and the availability snapshot is one more red head.
   Both read the network for a pushed commit; committing the plan first makes HEAD a commit
   no remote has. They are taken on one pushed head and committed together.
3. The removal patch carries line numbers. An edit of `docs/HANDOFF.md`, `docs/PRIVACY-CI.md`
   or `scripts/secret_scan.py` above the passage the removal rewrites moves a hunk header, and
   both rehearsals carry the patch's digest. The handoff's generated status block, which the
   close rewrites, is tolerated only because it lies below that passage; a test holds it there.

The model. A `Record` is a set of committed files with the paths it was taken from (`reads`:
a change there makes it stale) and the paths it tolerates. A `Phase` is one command with the
paths it writes and the records it retakes. `violations(order)` walks an order and reports
every phase that needs a record an earlier phase has made stale, every record that does not
stand at the end, and every network step asked of a head no remote has. It is pure: it reads
no file. `reads` errs wide (a path listed there may leave the record current), so a clean
walk is sound and a reported hit may be a false alarm; tests hold each list to the code or
the committed record it stands for, where one exists.

    python3 scripts/close_chain.py check              # the order is clean; every control fires
    python3 scripts/close_chain.py status             # offline, writes nothing: where this checkout stands
    python3 scripts/close_chain.py impact PATH...     # which records a change to these paths makes stale
    python3 scripts/close_chain.py impact --since REV # the same for `git diff --name-only REV HEAD`
    python3 scripts/close_chain.py render [--write|--check]   # docs/CLOSE-CHAIN.md

What this is not. It runs no step, reads no network and makes no record current. `impact`
reads paths, not bytes: it cannot tell an edit below a hunk from one above. `status` asks the
gates that exist and adds one question of its own (`ledger_settled`). Whether a hosted run
ends green is GitHub's to say.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import close_verifier_audit_inputs as cva
import owner_decision_dossier as odd

_ROOT = Path(__file__).resolve().parent.parent
DOC = "docs/CLOSE-CHAIN.md"

STATS = "space/public/data/stats.json"
FOLLOWUP = ("docs/HISTORY-WAIVER-FOLLOWUP.json", "docs/HISTORY-WAIVER-FOLLOWUP.md")
OWNER = ("docs/HISTORY-WAIVER-OWNER-CHECK.json", "docs/HISTORY-WAIVER-OWNER-CHECK.md")
WAIVER_OWNER_PACKAGE = ("docs/WAIVER-OWNER-D149-D211.json", "docs/WAIVER-OWNER-D149-D211.md")
OWNER_DOSSIER = (odd.RECORD, odd.RENDERED)
# Every byte-pinned evidence input of the owner dossier, plus the rollback observations its
# generator globs and the generator itself. `docs/PRIVACY-ABSENCE.json` is deliberately absent:
# the dossier reads only stable fields from it because byte-pinning it would make the close circular.
OWNER_DOSSIER_READS = tuple(rel for rel, _role in odd.FIXED_EVIDENCE) + (
    "docs/observations/hf-rollback/**",
    "scripts/owner_decision_dossier.py",
)
WAIVER_OWNER_EVIDENCE = (
    "docs/HISTORY-WAIVER-FOLLOWUP.json",
    "docs/observations/waiver-rehearsal/w14-committed-record-b98baf3.json",
    "docs/observations/waiver-rehearsal/w14-integration-run-1-94ca359.json",
    "docs/observations/waiver-rehearsal/w14-narrowed-probe-25ca148.json",
    "docs/observations/waiver-rehearsal/w19-failed-HISTORY-WAIVER-FOLLOWUP.json",
    "docs/observations/waiver-rehearsal/w21-failed-HISTORY-WAIVER-FOLLOWUP.json",
    "docs/observations/waiver-rehearsal/postdelete-failed-6af3dc85abfb-20261207T023654Z.json",
    "docs/observations/waiver-rehearsal/postdelete-failed-172c7976e291-20261207T080746Z.json",
    "docs/observations/waiver-rehearsal/w12-committed-record-6124d48.json",
    "docs/observations/waiver-rehearsal/w13-integration-run-1-34be031.json",
    "docs/observations/waiver-rehearsal/w13-integration-run-2-8169b5e.json",
    "docs/observations/waiver-rehearsal/followup-record-history.json",
    "docs/observations/waiver-rehearsal/fourth-file-probes.json",
)
WAIVER_OWNER_READS = (
    *WAIVER_OWNER_EVIDENCE,
    "scripts/waiver_owner_decision_package.py",
    "scripts/history_waiver_followup.py",
    "scripts/waiver_equality_rule_analysis.py",
    "scripts/waiver_rule_decision.py",
)
PATCH = "docs/patches/history-waiver-removal.patch"
PLAN = ("docs/HF-PUBLISH-PLAN.json", "docs/HF-PUBLISH-PLAN.md")
AVAILABILITY = ("docs/AVAILABILITY.json", "docs/AVAILABILITY.md")
CONTINUITY = ("docs/HF-PLAN-CONTINUITY.json", "docs/HF-PLAN-CONTINUITY.md")
RUN_RECORD = ("docs/CI-RUNS.json", "docs/CI-RUNS.md")
LEDGER = ("docs/CI-RED-HISTORY.json", "docs/CI-RED-HISTORY.md")
# The two procedural artifacts the ledger moves. They are close-order records of what the
# run record and ledger carried when they were rendered, so their retake is part of the close
# rather than an untracked side commit after the ledger.
CHECKLIST = (
    "docs/observations/close-integration-checklist/checklist.json",
    "docs/observations/close-integration-checklist/checklist.md",
)
ADVERSARIAL_AUDIT = cva.OUTPUTS
ADVERSARIAL_AUDIT_READS = cva.READS
# The held-run owner packet (`scripts/ci_held_owner_packet.py`): the record of what the owner's
# decision on a held CI run rests on, its dated artifact receipt, its in-history rehearsal and
# its rendering. The paths are literals here and held to that module's constants in
# `tests/test_close_chain.py`, because importing it would pull the whole evidence-archive chain
# into every consumer of this pure table.
HELD_PACKET = (
    "docs/observations/held-run-owner-packet/packet.json",
    "docs/observations/held-run-owner-packet/artifact-receipt.json",
    "docs/observations/held-run-owner-packet/history-rehearsal.json",
    "docs/CI-HELD-RUN-OWNER-PACKET.md",
)
# What the committed packet bytes are taken from: the rehearsal's fingerprinted inputs (the gate
# programs whose outcomes it records, the tolerance source and the packet program itself) and the
# held and admitted report trees it fingerprints. `docs/CI-RUNS.json` and `docs/archive/` are
# deliberately absent: the packet's design keeps what moves with every integration out of the
# stored record exactly so that the close's run-record retake cannot circle back into it.
HELD_PACKET_READS = (
    "scripts/ci_held_owner_packet.py",
    "scripts/dinov2_owner_decision.py",
    "scripts/check_ci_observations.py",
    "scripts/dinov2_observations.py",
    "scripts/evidence_archive.py",
    "scripts/check_dinov2_reextraction.py",
    "docs/observations/ci-runs-held/**",
    "docs/observations/ci-runs/**",
)
W16_REHEARSAL = "docs/W16-RED-RUNS-EVIDENCE-REHEARSAL.json"
CHECKLIST_READS = (
    RUN_RECORD[0],
    LEDGER[0],
    W16_REHEARSAL,
    "scripts/close_chain.py",
    "scripts/close_endgame.py",
    "scripts/close_runs.py",
    "scripts/close_automation.py",
    "scripts/close_integration_checklist.py",
)
ABSENCE = "docs/PRIVACY-ABSENCE.json"
STAMP = "paper/generated/provenance.tex"
HANDOFF = "docs/HANDOFF.md"
# A write narrower than its file. A record may tolerate the part and not the file.
HANDOFF_BLOCK = HANDOFF + "#ci-runs-status-block"
STAMP_LINE = STAMP + "#revision-line"
# The close's retake of the run record: `ci-record-close` refuses a head whose run is not green.
RUN_RECORD_AT_CLOSE = tuple(p + "#retaken-by-the-close" for p in RUN_RECORD)
CLOSE_WRITES = (*RUN_RECORD_AT_CLOSE, HANDOFF_BLOCK, STAMP_LINE)
REMOVAL_EDITED = ("scripts/secret_scan.py", "docs/PRIVACY-CI.md", HANDOFF)
# The paper's page accounts (D183, D195, D202): which page of the candidate record and of the
# tree's paper a program has read, and that no person has read any. Offline renderings of the
# candidate record, the ledger of reads and the paper's files.
PAPER_CANDIDATE = ("docs/PAPER-RC.json", "docs/PAPER-RC.md")
PAPER_LEDGER = "docs/PAPER-READ-LEDGER.json"
PAPER_ACCOUNTS = (
    "docs/PAPER-READ-COVERAGE.json", "docs/PAPER-READ-COVERAGE.md", "docs/PAPER-READ-DEBT.json", "docs/PAPER-READ-DEBT.md",
    "docs/PAPER-RC-RECONCILE.json", "docs/PAPER-RC-RECONCILE.md",
)  # fmt: skip
PAPER_STATUS_BLOCK = HANDOFF + "#paper-rc-status-block"
# What the candidate record repeats from outside paper/ (`paper_release_candidate.RECORDED_OUTSIDE_PAPER`).
PAPER_RECORDED_OUTSIDE = ("MEASUREMENT_CARD.json", "CITATION.cff", ".zenodo.json")
# The other documents a defect listed in the ledger is looked for in (`paper_read_coverage.tree_check`).
PAPER_DEFECT_DOCUMENTS = ("docs/WRITEUP.md", "docs/blog-vernier.md", "space/README.md")


@dataclass(frozen=True)
class Record:
    key: str
    files: tuple[str, ...]
    reads: tuple[str, ...]
    tolerates: tuple[str, ...] = ()
    gate: str = ""
    why: str = ""


@dataclass(frozen=True)
class Phase:
    key: str
    command: str
    writes: tuple[str, ...] = ()
    retakes: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()  # records that must stand when the phase starts
    pushed: bool = False  # reads the remote for HEAD: no commit since the last push
    push: bool = False
    what: str = ""


RECORDS: tuple[Record, ...] = (
    Record(
        "space-stats", (STATS,),
        ("tests/**", "docs/DECISIONS.md", "data/**", "MEASUREMENT_CARD.json", "space/public/data/frames.json", "scripts/export_space_data.py"),
        gate="make waiver-chain-status", why="counts `def test_` under tests/ and the entries of docs/DECISIONS.md (D102)",
    ),  # fmt: skip
    Record(
        "removal-patch", (PATCH,), REMOVAL_EDITED, tolerates=(HANDOFF_BLOCK,),
        gate="make waiver-chain-status", why="a unified diff with line numbers of the three files the removal edits",
    ),  # fmt: skip
    Record(
        "post-delete-rehearsal", FOLLOWUP, ("docs/DECISIONS.md", PATCH, *REMOVAL_EDITED), tolerates=(HANDOFF_BLOCK,),
        gate="make waiver-followup-check", why="names the entry number the removal would take (D156) and the patch's digest",
    ),  # fmt: skip
    Record(
        "runbook-rehearsal", OWNER, (PATCH, *REMOVAL_EDITED, *FOLLOWUP, "docs/HISTORY-WAIVER-CLEANUP.json"), tolerates=(HANDOFF_BLOCK,),
        gate="make waiver-owner-check", why="the runbook's lines as printed, the patch's digest, a post-delete rehearsal of this checkout",
    ),  # fmt: skip
    Record(
        "waiver-owner-package", WAIVER_OWNER_PACKAGE, WAIVER_OWNER_READS,
        gate="make check-waiver-owner-d149-d211", why="reads the post-delete rehearsal's JSON and the waiver run/probe evidence byte for byte; the owner question stays NOT DECIDED",
    ),  # fmt: skip
    Record(
        "held-run-owner-packet", HELD_PACKET, HELD_PACKET_READS,
        gate="make check-ci-held-owner-packet", why="the in-history rehearsal fingerprints the held and admitted reports, the tolerance source and the gate programs whose outcomes it records; the adversarial audit reads it and the owner dossier byte-pins it, so it is retaken before both and never after them",
    ),  # fmt: skip
    Record(
        "owner-decision-dossier", OWNER_DOSSIER, OWNER_DOSSIER_READS,
        gate="make check-owner-decision-dossier", why="hash-pins the snapshot and owner evidence after those snapshots are retaken; the privacy absence record is a stable-field input, not byte-pinned, so the close has no hash circle",
    ),  # fmt: skip
    Record(
        "paper-read-accounts", PAPER_ACCOUNTS,
        ("paper/**", *PAPER_RECORDED_OUTSIDE, *PAPER_CANDIDATE, PAPER_LEDGER, "docs/PAPER-READ.md", *PAPER_DEFECT_DOCUMENTS, "docs/DECISIONS.md", HANDOFF, DOC, "Makefile"),
        tolerates=(STAMP_LINE, HANDOFF_BLOCK),
        gate="make check-paper-read-accounts CLOSE=1",
        why="say whether the candidate record is of the tree's paper and count a program's reads of each page by its text digest; a person's reads are a separate count, and it is none while the ledger holds no attestation (D183, D195, D202)",
    ),  # fmt: skip
    Record(
        "hf-plan", PLAN,
        (
            "data/**", "CONTRACTS.md", "docs/PRE-REGISTRATION.md", "docs/RUBRIC.md", "MEASUREMENT_CARD.json", "MEASUREMENT_CARD.POSTHOC.json", "space/**",
            "scripts/export_hf_dataset.py", "scripts/export_hf_model.py", "scripts/export_space_data.py", "scripts/hf_publish.py",
        ),
        gate="make check-hf-publish", why="every staged dataset and model file, the tracked Space files and the Space build (D125, D145)",
    ),  # fmt: skip
    Record(
        "availability", AVAILABILITY,
        ("data/**", "MEASUREMENT_CARD.json", "space/public/data/**", "paper/**", "CITATION.cff", ".zenodo.json"), tolerates=(STAMP_LINE,),
        gate="make check-release-metadata", why="the files it compared with the Hub, the card digest, the names under paper/ that differ from the tag (D125)",
    ),  # fmt: skip
    Record(
        "hf-plan-continuity", CONTINUITY, (PLAN[0],),
        gate="make check-hf-plan-continuity FRESH=1", why="ends at the commit that holds the newest plan (D190)",
    ),  # fmt: skip
    Record(
        "ci-red-ledger", LEDGER, (RUN_RECORD[0],), tolerates=(RUN_RECORD_AT_CLOSE[0],),
        gate="make check-ci-red-history STRICT=1", why="every red run the run record lists; the close's retake is tolerated because it refuses a red head, and only if it adds no other red run",
    ),  # fmt: skip
    Record(
        "close-verifier-adversarial-audit", ADVERSARIAL_AUDIT, ADVERSARIAL_AUDIT_READS,
        tolerates=(RUN_RECORD_AT_CLOSE[0], HANDOFF_BLOCK),
        gate="make check-close-verifier-adversarial-audit",
        why="the procedural audit reads the run record, red ledger, boundary/held-run freshness surfaces and handoff posture; the close's green-gated run-record retake and status block are tolerated because they cannot add red evidence or change that posture by construction",
    ),  # fmt: skip
    Record(
        "close-integration-checklist", CHECKLIST, CHECKLIST_READS, tolerates=(RUN_RECORD_AT_CLOSE[0],),
        gate="make check-close-integration-checklist",
        why="the walkable checklist is of the settled ledger: it is regenerated after the ledger and settlement, before the absence record. The close's own run-record retake is tolerated because it refuses a red head, adds no red run, and the checklist carries no volatile observation metadata that retake could move",
    ),  # fmt: skip
    Record(
        "privacy-absence", (ABSENCE,), ("**",), tolerates=CLOSE_WRITES,
        gate="make check-privacy-receipt CLOSE=1", why="of the tree its search ran on; behind by anything but what a close writes is `behind`",
    ),  # fmt: skip
    Record(
        "paper-stamp", (STAMP,), ("**",),
        gate="make check-paper-stamp", why="names the newest commit that changed anything but the stamp (D111)",
    ),  # fmt: skip
    Record(
        "ci-run-record", RUN_RECORD, ("**",), tolerates=(HANDOFF_BLOCK, STAMP_LINE),
        gate="make check-ci-record-close", why="the tree at HEAD is the tree GitHub passed, apart from the statement that it passed (D140)",
    ),  # fmt: skip
)
BY_RECORD = {r.key: r for r in RECORDS}
VALIDATE_HELD = ("space-stats", "removal-patch", "post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", "held-run-owner-packet", "paper-read-accounts", "owner-decision-dossier", "hf-plan", "availability", "close-verifier-adversarial-audit")
# The dated snapshots cannot be of HEAD before push-1. The owner dossier is retaken only after
# those snapshots because it hash-pins them; before push-1 it is part of the content validation
# state, not a record this order can have retaken.
PRE_PUSH_VALIDATE_HELD = tuple(key for key in VALIDATE_HELD if key not in ("hf-plan", "availability", "owner-decision-dossier"))
ALL_RECORDS = tuple(r.key for r in RECORDS)
SNAPSHOT_ORDERED_RECORDS = ("hf-plan", "availability", "hf-plan-continuity", "owner-decision-dossier")


def _dedupe(keys: Iterable[str]) -> tuple[str, ...]:
    """Keys in first-use order. The push tables are data, so duplication is a table bug."""
    out: list[str] = []
    for key in keys:
        if key not in out:
            out.append(key)
    return tuple(out)


# The executable admission set for each push. `Phase.requires` is the minimum the path walk
# needs; the push gate is deliberately stricter for the candidate and the closed head because
# a push is the point of no return after which staleness is hosted evidence. In particular
# push-2 is admitted only when the post-snapshot owner dossier, the two dated snapshots and
# their continuity record all stand: a red push-1 may carry those records stale by construction,
# but a candidate may not.
PUSH_GATE_RECORDS = {
    "push-1": PRE_PUSH_VALIDATE_HELD,
    "push-2": _dedupe((*VALIDATE_HELD, "hf-plan-continuity", "ci-red-ledger", "privacy-absence", "paper-stamp")),
    "push-3": ALL_RECORDS,
}

# Generated close-evidence artifacts that are not close records in their own right but are
# inside `make test`. The ledger phase can make both stale; the automation retakes them after
# the ledger, and every push admission asks their checks so an operator who bypassed that step
# cannot push the staleness silently.
PROCEDURAL_GENERATED_CHECKS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "close-integration-checklist",
        ("scripts/close_integration_checklist.py", "check"),
        "make close-integration-checklist",
    ),
    (
        "close-verifier-adversarial-audit",
        ("scripts/close_verifier_adversarial_audit.py", "--check"),
        "make close-verifier-adversarial-audit",
    ),
)

CONTENT = Phase(
    "content", "merges, decision entries (the integration's own included), tests, the evidence archive, handoff prose, `make ci-runs-status`",
    writes=("**",), what="everything a person or a merge writes; nothing below survives a second visit here",
)  # fmt: skip
PAPER_ACCOUNTS_PHASE = Phase(
    "paper-read-accounts", "make paper-read-accounts", (PAPER_STATUS_BLOCK, *PAPER_ACCOUNTS), retakes=("paper-read-accounts",),
    what="offline, rerenders only: after a paper edit it writes that the candidate record is stale and the page account is of an earlier paper. It reads no page; a rebuild of the candidate (`make paper-rc`, with a program's read of the changed pages entered in the ledger) belongs to `content`, and no step of the order stands for a person's read",
)  # fmt: skip
SPACE_STATS = Phase("space-stats", "make space-stats", (STATS,), retakes=("space-stats",))
REMOVAL_PATCH = Phase("removal-patch", "python3 scripts/history_waiver_cleanup.py patch --write", (PATCH,), retakes=("removal-patch",))
POST_DELETE = Phase(
    "post-delete-rehearsal", "make waiver-followup-rehearse", FOLLOWUP, retakes=("post-delete-rehearsal",), requires=("space-stats", "removal-patch"),
    what="slow, offline; `make -k validate` on the tree the removal leaves. `make waiver-rehearsal-preflight` first",
)  # fmt: skip
RUNBOOK = Phase("runbook-rehearsal", "make waiver-runbook-rehearse", OWNER, retakes=("runbook-rehearsal",), requires=("removal-patch", "post-delete-rehearsal"), what="slow, offline")
WAIVER_OWNER_PACKAGE_PHASE = Phase(
    "waiver-owner-package", "make waiver-owner-d149-d211", WAIVER_OWNER_PACKAGE, retakes=("waiver-owner-package",), requires=("post-delete-rehearsal",),
    what="offline; regenerates the owner package after the post-delete rehearsal it reads. It decides nothing",
)  # fmt: skip
HELD_PACKET_PHASE = Phase(
    "held-run-owner-packet", "make ci-held-owner-packet-rehearse && make ci-held-owner-packet", HELD_PACKET, retakes=("held-run-owner-packet",),
    what="offline, minutes, needs a clean tree; the in-history rehearsal in clones of HEAD, then the packet. Lawful only here: after the content it fingerprints, before the audit that reads it and the dossier that byte-pins it. It decides nothing and moves no report",
)  # fmt: skip
AUDIT_PRE_PUSH_PHASE = Phase(
    "close-verifier-adversarial-audit", "make close-verifier-adversarial-audit", ADVERSARIAL_AUDIT, retakes=("close-verifier-adversarial-audit",),
    what="offline, seconds; prove the procedural audit is current before the first pushed head is asked to validate. It decides and ledgers nothing",
)  # fmt: skip
PUSH_SNAPSHOT_HEAD = Phase("push-1", "git push", push=True, requires=PRE_PUSH_VALIDATE_HELD, what="the head the snapshots are taken on; its hosted run is red (the snapshots are stale on it) and is ledgered below")
SNAPSHOTS = Phase(
    "snapshots", "make space && make hf-plan && make availability", (*PLAN, *AVAILABILITY), retakes=("hf-plan", "availability"), requires=("space-stats",), pushed=True,
    what="network, read-only; both on the one pushed head, one commit of the four files",
)  # fmt: skip
CONTINUITY_PHASE = Phase("hf-plan-continuity", "make hf-plan-continuity", CONTINUITY, retakes=("hf-plan-continuity",), requires=("hf-plan",), what="offline; after the commit that holds the plan")
OWNER_DOSSIER_PHASE = Phase(
    "owner-decision-dossier", "make owner-decision-dossier", OWNER_DOSSIER, retakes=("owner-decision-dossier",), requires=("waiver-owner-package", "held-run-owner-packet", "hf-plan", "availability", "hf-plan-continuity"),
    what="offline; after the snapshots it hash-pins. It decides nothing and does not byte-pin the privacy absence record, so the later absence rewrite cannot circle back into it",
)  # fmt: skip
RUN_RECORD_PHASE = Phase(
    "ci-runs-record", "make close-runs-settlement-plan && make ci-runs-all BRANCH=<this branch> HEAD_SHA=<every owed closed head it prints> && make ci-runs-status", (*RUN_RECORD, HANDOFF_BLOCK),
    what="network, read-only; after the run of every pushed head has finished, so no run it lists can still end red. The retake carries forward every branch the committed record names and never fewer runs per branch than it had (D229): ALSO names only a branch the record does not, HEAD_SHA reads exact owed closed commits (D224), and a run committed evidence is filed under — a held run among them — refuses the write rather than drop",
)  # fmt: skip
LEDGER_PHASE = Phase(
    "ci-red-ledger", "make ci-red-history-observe && make ci-red-history && make check-ci-red-history STRICT=1", LEDGER, retakes=("ci-red-ledger",),
    what="network, read-only, then offline; the whole-listing observation is taken at the content head before the ledger commit, the run record's finished red rows are copied second, and `make check-ci-red-history STRICT=1` passes before the ledger files are committed alone",
)
AUDIT_AFTER_LEDGER_PHASE = Phase(
    "close-verifier-adversarial-audit-after-ledger", "make close-verifier-adversarial-audit", ADVERSARIAL_AUDIT, retakes=("close-verifier-adversarial-audit",), requires=("ci-red-ledger",),
    what="offline, seconds; the dependency-aware fixed-point retake after the run record and ledger move. The write is repeated by the target until a second rewrite moves no byte",
)  # fmt: skip
RUNS_SETTLED = Phase(
    "close-runs-settled", "make close-runs-preclose", requires=("ci-red-ledger",),
    what="offline, writes nothing; refuses while a closed head's run is in no committed record, a listed run of a head pushed since the last close is unfinished, or a red one is not in the ledger (`docs/CLOSE-RUNS.md`)",
)  # fmt: skip
CHECKLIST_PHASE = Phase(
    "close-integration-checklist", "make close-integration-checklist", CHECKLIST, retakes=("close-integration-checklist",), requires=("ci-red-ledger",),
    what="offline; regenerates the walkable checklist after the ledger is settled, so the owed-red enumeration it carries is of the final ledger. Without this phase the ledger retake leaves the committed checklist stale with no step that retakes it",
)  # fmt: skip
ABSENCE_PHASE = Phase(
    "privacy-absence", "make privacy-record-absence", (ABSENCE,), retakes=("privacy-absence",), requires=(*VALIDATE_HELD, "hf-plan-continuity", "ci-red-ledger", "close-integration-checklist"),
    what="committed alone; `make check-privacy-receipt FRESH=1` passes here and only here",
)  # fmt: skip
STAMP_PHASE = Phase("paper-stamp", "make paper-tables", (STAMP_LINE,), retakes=("paper-stamp",), what="committed alone")
PUSH_CANDIDATE = Phase("push-2", "git push", push=True, requires=(*VALIDATE_HELD, "privacy-absence"), what="the head whose hosted run must end green in every job")
CLOSE_RECORD = Phase(
    "ci-record-close", "make ci-record-close BRANCH=<this branch> WAIT=<minutes>", (*RUN_RECORD_AT_CLOSE, HANDOFF_BLOCK), retakes=("ci-run-record",), pushed=True,
    what="refuses unless the pushed head's run is green; first of its two commits",
)  # fmt: skip
CLOSE_STAMP = Phase("ci-record-close-stamp", "(the same command, its second commit)", (STAMP_LINE,), retakes=("paper-stamp",))
PUSH_CLOSED = Phase("push-3", "git push", push=True, requires=ALL_RECORDS, what="the closed head")
CLOSED = Phase(
    "closed",
    "make check-ci-record-close && make check-privacy-receipt CLOSE=1 && make check-ci-red-history STRICT=1 && make check-close-verifier-adversarial-audit && make check-paper-stamp && make waiver-chain-status && make check-owner-decision-dossier && make check-paper-read-accounts CLOSE=1 && make close-runs-witness && make check-close-integration-checklist",
    requires=ALL_RECORDS, what="offline, writes nothing; every check exits 0 on the closed head (the last prints its run as owed: no commit records its own run)",
)  # fmt: skip

ORDER: tuple[Phase, ...] = (
    CONTENT, PAPER_ACCOUNTS_PHASE, SPACE_STATS, REMOVAL_PATCH, POST_DELETE, RUNBOOK, WAIVER_OWNER_PACKAGE_PHASE, HELD_PACKET_PHASE, AUDIT_PRE_PUSH_PHASE, PUSH_SNAPSHOT_HEAD, SNAPSHOTS, CONTINUITY_PHASE,
    OWNER_DOSSIER_PHASE, RUN_RECORD_PHASE, LEDGER_PHASE, AUDIT_AFTER_LEDGER_PHASE, RUNS_SETTLED, CHECKLIST_PHASE, ABSENCE_PHASE, STAMP_PHASE, PUSH_CANDIDATE, CLOSE_RECORD, CLOSE_STAMP, PUSH_CLOSED, CLOSED,
)  # fmt: skip


# --- executable push admission --------------------------------------------------------------------


def push_gate_table_errors() -> list[str]:
    """Pure. The executable admission tables agree with the close order they enforce.

    The first pushed head is the one place the dated snapshots and the dossier may be stale:
    those records cannot name a commit before it exists. The candidate and closed heads have no
    such excuse. This function is deliberately conservative: a record admitted by the table
    must exist, be retaken before that push, and include every record the push phase already
    declares as required.
    """
    out: list[str] = []
    pushes = [phase for phase in ORDER if phase.push]
    if set(PUSH_GATE_RECORDS) != {phase.key for phase in pushes}:
        out.append(f"push admission keys are {sorted(PUSH_GATE_RECORDS)}, not the order's pushes {[p.key for p in pushes]}")
    keys = [phase.key for phase in ORDER]
    retaken_at: dict[str, int] = {}
    for index, phase in enumerate(ORDER):
        for key in phase.retakes:
            retaken_at.setdefault(key, index)
    for phase in pushes:
        required = PUSH_GATE_RECORDS.get(phase.key, ())
        if len(required) != len(set(required)):
            out.append(f"`{phase.key}` admission records contain a duplicate")
        for key in required:
            if key not in BY_RECORD:
                out.append(f"`{phase.key}` admission names `{key}`, which is not a record")
            elif retaken_at.get(key, len(keys)) >= keys.index(phase.key):
                out.append(f"`{phase.key}` requires `{key}`, but no earlier phase retakes it")
        for key in phase.requires:
            if key not in required:
                out.append(f"`{phase.key}` declares `{key}` as required, but executable admission omits it")
    first = PUSH_GATE_RECORDS.get("push-1", ())
    candidate = PUSH_GATE_RECORDS.get("push-2", ())
    closed = PUSH_GATE_RECORDS.get("push-3", ())
    for key in SNAPSHOT_ORDERED_RECORDS:
        if key in first:
            out.append(f"push-1 admission requires `{key}`, which cannot describe that head before it is pushed")
        if key not in candidate:
            out.append(f"push-2 admission omits post-snapshot record `{key}`")
    if closed != ALL_RECORDS:
        out.append("push-3 admission is not every close record")
    return out


def push_refusals(
    stale: Mapping[str, Sequence[str]],
    push_key: str,
    procedural: Sequence[Mapping[str, Any]] = (),
) -> list[str]:
    """Pure. Why `push_key` may not happen on a tree with these record standings.

    A missing record key is a refusal, not a pass: admission is positive evidence that every
    required generated artifact was evaluated as current. The caller supplies the standings so
    this function is testable without a repository. `procedural` rows are the already-executed
    freshness checks of close-evidence artifacts that are not close records themselves.
    """
    if push_key not in PUSH_GATE_RECORDS:
        raise ValueError(f"unknown push `{push_key}`; expected one of {', '.join(PUSH_GATE_RECORDS)}")
    out: list[str] = []
    for key in PUSH_GATE_RECORDS[push_key]:
        if key not in stale:
            out.append(f"`{push_key}` needs `{key}`, which was not evaluated")
            continue
        for reason in stale[key]:
            out.append(f"`{push_key}` needs `{key}`, which is not of this checkout: {reason}")
    for row in procedural:
        reasons = [str(reason) for reason in row.get("why_not", [])]
        for reason in reasons:
            out.append(
                f"`{push_key}` needs generated artifact `{row.get('check')}` to be current: {reason}; "
                f"retake it with `{row.get('retake')}` after the red-ledger retake and before the privacy absence record"
            )
    return out


# --- the walk -------------------------------------------------------------------------------------


def _bare(path: str) -> str:
    return path.split("#", 1)[0]


def hits(record: Record, write: str) -> bool:
    """A write to `write` makes `record` stale: the path is one it was taken from, is not one of
    its own files, and neither the path nor the named part of it is tolerated."""
    bare = _bare(write)
    if bare in record.files or write in record.tolerates:
        return False
    return any(fnmatch.fnmatchcase(bare, pattern) for pattern in record.reads)


def violations(order: Sequence[Phase], records: Sequence[Record] = RECORDS) -> list[str]:
    """Pure. Every reason `order` is not a close: a phase that needs a record which is not taken
    or which an earlier phase made stale, a network phase on a head no remote has, and a record
    that does not stand after the last phase. Empty for an order with no circle."""
    by_key = {r.key: r for r in records}
    taken: set[str] = set()
    stale: dict[str, tuple[str, str]] = {}
    unpushed = True
    out: list[str] = []
    for phase in order:
        for key in phase.requires:
            if key not in taken:
                out.append(f"`{phase.key}` needs `{key}`, which no earlier phase has taken")
            elif key in stale:
                by, path = stale[key]
                out.append(f"`{phase.key}` needs `{key}`, which `{by}` made stale by writing {path}")
        if phase.pushed and unpushed:
            out.append(f"`{phase.key}` reads the remote for HEAD, and a commit was made since the last push")
        for write in phase.writes:
            for record in records:
                if record.key in taken and record.key not in phase.retakes and hits(record, write):
                    stale.setdefault(record.key, (phase.key, write))
        for key in phase.retakes:
            if key not in by_key:
                raise KeyError(key)
            taken.add(key)
            stale.pop(key, None)
        if phase.push:
            unpushed = False
        elif phase.writes:
            unpushed = True
    for record in records:
        if record.key not in taken:
            out.append(f"`{record.key}` is never taken")
        elif record.key in stale:
            by, path = stale[record.key]
            out.append(f"`{record.key}` does not stand at the end: `{by}` wrote {path} after it")
    return out


def _moved(order: Sequence[Phase], key: str, after: str) -> tuple[Phase, ...]:
    """`order` with the phase `key` taken out and put back right after the phase `after`."""
    phase = next(p for p in order if p.key == key)
    rest = [p for p in order if p.key != key]
    at = next(i for i, p in enumerate(rest) if p.key == after) + 1
    return (*rest[:at], phase, *rest[at:])


def _inserted(order: Sequence[Phase], phase: Phase, after: str) -> tuple[Phase, ...]:
    at = next(i for i, p in enumerate(order) if p.key == after) + 1
    return (*order[:at], phase, *order[at:])


def _edit(key: str, *writes: str) -> Phase:
    return Phase(key, "(a commit)", writes)


_PLAN_ALONE = Phase("hf-plan-committed-alone", "make space && make hf-plan, then a commit", PLAN, retakes=("hf-plan",), requires=("space-stats",), pushed=True)
_AVAILABILITY_ALONE = Phase("availability-after-that-commit", "make availability", AVAILABILITY, retakes=("availability",), pushed=True)


@dataclass(frozen=True)
class Control:
    key: str
    what: str
    order: tuple[Phase, ...]
    expect: tuple[str, ...]  # each must be a substring of some violation


# Orders that have been written down, run, or are one slip away. Each must be refused, and for
# the reason given: a control that stops firing means the model no longer sees that circle.


def cc_order_with_both_before_ledger() -> tuple[Phase, ...]:
    """The close order with both ledger-moved procedural artifacts incorrectly before the ledger."""
    order = _moved(ORDER, "close-integration-checklist", "ci-runs-record")
    return _moved(order, "close-verifier-adversarial-audit-after-ledger", "close-integration-checklist")

CONTROLS: tuple[Control, ...] = (
    Control(
        "ledger-after-the-close", "`make ci-red-history` once the run record is final, as its docstring said before this table",
        _moved(ORDER, "ci-red-ledger", "ci-record-close-stamp"),
        ("`privacy-absence` does not stand at the end: `ci-red-ledger` wrote docs/CI-RED-HISTORY.json", "`ci-run-record` does not stand at the end: `ci-red-ledger`", "`privacy-absence` needs `ci-red-ledger`"),
    ),  # fmt: skip
    Control(
        "ledger-never-retaken-after-a-new-red-run", "the run record is retaken (not by the close) after the ledger and the ledger is left",
        _inserted(ORDER, Phase("ci-runs-again", "make ci-runs-all", (*RUN_RECORD, HANDOFF_BLOCK)), "ci-red-ledger"),
        ("`privacy-absence` needs `ci-red-ledger`, which `ci-runs-again` made stale",),
    ),  # fmt: skip
    Control(
        "runs-held-before-the-ledger", "`make close-runs-preclose` run on the run record, before the ledger holds what the record lists",
        _moved(ORDER, "close-runs-settled", "ci-runs-record"),
        ("`close-runs-settled` needs `ci-red-ledger`, which no earlier phase has taken",),
    ),  # fmt: skip
    Control(
        "entry-after-the-rehearsal", "a decision entry appended after the post-delete rehearsal (what D194's commit did to the tenth wave's record)",
        _inserted(ORDER, _edit("late-entry", "docs/DECISIONS.md"), "runbook-rehearsal"),
        ("needs `post-delete-rehearsal`, which `late-entry` made stale", "needs `space-stats`, which `late-entry` made stale"),
    ),  # fmt: skip
    Control(
        "test-added-after-the-snapshots", "a test file added after the snapshots: the Space counts tests, and both snapshots hash the count",
        _inserted(ORDER, _edit("late-test", "tests/test_added_late.py"), "snapshots"),
        ("needs `space-stats`, which `late-test` made stale",),
    ),  # fmt: skip
    Control(
        "space-stats-after-the-snapshots", "`make space-stats` rerun after the snapshots",
        _moved(ORDER, "space-stats", "snapshots"),
        ("needs `hf-plan`, which `space-stats` made stale", "needs `availability`, which `space-stats` made stale", "`post-delete-rehearsal` needs `space-stats`, which no earlier phase has taken"),
    ),  # fmt: skip
    Control(
        "plan-committed-before-availability", "the plan committed alone and the availability snapshot asked of that commit without a push",
        tuple(q for p in ORDER for q in ((_PLAN_ALONE, _AVAILABILITY_ALONE) if p.key == "snapshots" else (p,))),
        ("`availability-after-that-commit` reads the remote for HEAD, and a commit was made since the last push",),
    ),  # fmt: skip
    Control(
        "snapshots-without-a-push", "the snapshots taken on a head no remote has",
        tuple(p for p in ORDER if p.key != "push-1"),
        ("`snapshots` reads the remote for HEAD",),
    ),  # fmt: skip
    Control(
        "handoff-prose-after-the-rehearsals", "the handoff's prose edited after the rehearsals: the removal patch carries its line numbers",
        _inserted(ORDER, _edit("late-handoff-prose", HANDOFF), "hf-plan-continuity"),
        ("needs `removal-patch`, which `late-handoff-prose` made stale", "needs `runbook-rehearsal`, which `late-handoff-prose` made stale"),
    ),  # fmt: skip
    Control(
        "absence-record-after-the-stamp-and-no-stamp-again", "the absence record committed after the stamp, and the head pushed as it is",
        tuple(p for p in _moved(ORDER, "privacy-absence", "paper-stamp") if p.key not in ("ci-record-close", "ci-record-close-stamp")),
        ("`paper-stamp` does not stand at the end: `privacy-absence` wrote docs/PRIVACY-ABSENCE.json",),
    ),  # fmt: skip
    Control(
        "absence-record-after-the-close", "the absence record retaken on the closed head (the tenth integration's FRESH=1)",
        _moved(ORDER, "privacy-absence", "ci-record-close-stamp"),
        ("`ci-run-record` does not stand at the end: `privacy-absence` wrote docs/PRIVACY-ABSENCE.json", "`paper-stamp` does not stand at the end"),
    ),  # fmt: skip
    Control(
        "a-fix-after-the-absence-record", "any commit between the absence record and the close that no close writes (a repaired test, a merge)",
        _inserted(ORDER, _edit("late-fix", "scripts/anything.py"), "paper-stamp"),
        ("`push-2` needs `privacy-absence`, which `late-fix` made stale", "`privacy-absence` does not stand at the end"),
    ),  # fmt: skip
    Control(
        "handoff-prose-in-the-close", "the close's commit also edits the handoff outside its generated block",
        _inserted(ORDER, _edit("handoff-prose-in-close", HANDOFF), "ci-record-close"),
        ("`privacy-absence` does not stand at the end: `handoff-prose-in-close`", "`ci-run-record` does not stand at the end: `handoff-prose-in-close`"),
    ),  # fmt: skip
    Control(
        "paper-edit-after-the-page-accounts", "a paper source edited after the page accounts were rendered: they still call the candidate record current and the account the tree's",
        _inserted(ORDER, _edit("late-paper-edit", "paper/vernier.tex"), "snapshots"),
        ("needs `paper-read-accounts`, which `late-paper-edit` made stale", "needs `availability`, which `late-paper-edit` made stale"),
    ),  # fmt: skip
    Control(
        "candidate-rebuilt-after-the-page-accounts", "`make paper-rc` rerun after the page accounts: the coverage and the reconciliation are of the previous record's pages (what the thirteenth integration's rebuild at 41e3b2f would have left without their retake)",
        _inserted(ORDER, Phase("late-rebuild", "make paper-rc", (*PAPER_CANDIDATE, PAPER_STATUS_BLOCK)), "removal-patch"),
        ("needs `paper-read-accounts`, which `late-rebuild` made stale by writing docs/PAPER-RC.json", "needs `removal-patch`, which `late-rebuild` made stale"),
    ),  # fmt: skip
    Control(
        "ledger-read-entered-after-the-page-accounts", "a read entered in the ledger after the page accounts: the counts of both kinds of reader are the earlier ledger's",
        _inserted(ORDER, _edit("late-ledger-read", PAPER_LEDGER), "hf-plan-continuity"),
        ("`privacy-absence` needs `paper-read-accounts`, which `late-ledger-read` made stale",),
    ),  # fmt: skip
    Control(
        "page-accounts-after-the-rehearsals", "the page accounts rendered after the rehearsals: the handoff's statement about the candidate record is rewritten, and the removal patch carries the handoff's line numbers",
        _moved(ORDER, "paper-read-accounts", "runbook-rehearsal"),
        ("needs `removal-patch`, which `paper-read-accounts` made stale", "needs `runbook-rehearsal`, which `paper-read-accounts` made stale"),
    ),  # fmt: skip
    Control(
        "page-accounts-after-the-absence-record", "the page accounts rendered once the candidate is pushed, to make a stale record say so on the closed head",
        _moved(ORDER, "paper-read-accounts", "push-2"),
        ("`privacy-absence` needs `paper-read-accounts`, which no earlier phase has taken", "`privacy-absence` does not stand at the end: `paper-read-accounts` wrote"),
    ),  # fmt: skip
    Control(
        "close-without-the-page-accounts", "the order as it stood before this record: nothing renders the page accounts and the close does not ask for them",
        tuple(p for p in ORDER if p.key != "paper-read-accounts"),
        ("`privacy-absence` needs `paper-read-accounts`, which no earlier phase has taken", "`paper-read-accounts` is never taken"),
    ),  # fmt: skip
    Control(
        "close-without-the-second-stamp", "the run record committed and the stamp not retaken (the sixth verifier's blocking finding 2)",
        tuple(p for p in ORDER if p.key != "ci-record-close-stamp"),
        ("`paper-stamp` does not stand at the end: `ci-record-close` wrote docs/CI-RUNS.json",),
    ),  # fmt: skip
    Control(
        "owner-package-never-retaken-after-the-rehearsal", "the post-delete rehearsal is retaken and the waiver owner package is not: the fifteenth close's stale generated artifact, repeated",
        tuple(p for p in ORDER if p.key != "waiver-owner-package"),
        ("`push-1` needs `waiver-owner-package`, which no earlier phase has taken", "`privacy-absence` needs `waiver-owner-package`, which no earlier phase has taken", "`waiver-owner-package` is never taken"),
    ),  # fmt: skip
    Control(
        "ledger-moved-artifacts-never-retaken", "the red ledger is retaken and the checklist/audit that render its evidence are left stale (the eighteenth verifier's blocking finding B2)",
        tuple(p for p in ORDER if p.key not in ("close-integration-checklist", "close-verifier-adversarial-audit-after-ledger")),
        ("`privacy-absence` needs `close-integration-checklist`, which no earlier phase has taken", "`close-verifier-adversarial-audit` does not stand at the end", "`close-integration-checklist` is never taken"),
    ),  # fmt: skip
    Control(
        "ledger-moved-artifacts-before-the-ledger", "the checklist/audit are rendered before the ledger and then presented as evidence of the ledger's state",
        cc_order_with_both_before_ledger(),
        ("needs `ci-red-ledger`, which no earlier phase has taken", "which `ci-red-ledger` made stale by writing docs/CI-RED-HISTORY.json", "does not stand at the end: `ci-red-ledger` wrote docs/CI-RED-HISTORY.json"),
    ),  # fmt: skip
    Control(
        "ledger-retaken-after-its-moved-artifacts", "the ledger is moved after the artifacts that compare red evidence with it, so their ledgered rows are of the old ledger",
        _moved(ORDER, "ci-red-ledger", "close-integration-checklist"),
        ("`close-verifier-adversarial-audit` does not stand at the end: `ci-red-ledger` wrote docs/CI-RED-HISTORY.json", "`close-integration-checklist` does not stand at the end: `ci-red-ledger` wrote docs/CI-RED-HISTORY.json"),
    ),  # fmt: skip
    Control(
        "owner-packet-after-the-pre-push-audit", "the in-history rehearsal retaken after the pre-push adversarial audit: the audit reads the rehearsal and the packet program, so the pushed head would validate an audit of the previous packet's bytes",
        _moved(ORDER, "held-run-owner-packet", "close-verifier-adversarial-audit"),
        ("`push-1` needs `close-verifier-adversarial-audit`, which `held-run-owner-packet` made stale",),
    ),  # fmt: skip
    Control(
        "owner-packet-after-the-dossier", "the packet retaken after the owner dossier that byte-pins it: the dossier would pin the previous rehearsal's bytes, and the dossier is never retaken again",
        _moved(ORDER, "held-run-owner-packet", "owner-decision-dossier"),
        ("`owner-decision-dossier` needs `held-run-owner-packet`, which no earlier phase has taken", "`owner-decision-dossier` does not stand at the end: `held-run-owner-packet` wrote"),
    ),  # fmt: skip
    Control(
        "owner-packet-never-retaken", "the close run with the in-history rehearsal left stale (the wave-24 verifier's open `B2:held-run-history-rehearsal-stale` item, advanced)",
        tuple(p for p in ORDER if p.key != "held-run-owner-packet"),
        ("`push-1` needs `held-run-owner-packet`, which no earlier phase has taken", "`held-run-owner-packet` is never taken", "`owner-decision-dossier` needs `held-run-owner-packet`, which no earlier phase has taken"),
    ),  # fmt: skip
    Control(
        "snapshots-retaken-after-the-dossier", "the dated snapshots retaken a second time after the owner dossier: they are taken once, on the one pushed head, and a retake undoes the dossier and the continuity record that pin them",
        _inserted(ORDER, Phase("snapshots-again", "make space && make hf-plan && make availability", (*PLAN, *AVAILABILITY), retakes=("hf-plan", "availability"), pushed=True), "owner-decision-dossier"),
        ("`owner-decision-dossier` does not stand at the end: `snapshots-again` wrote", "`hf-plan-continuity` does not stand at the end: `snapshots-again` wrote", "needs `owner-decision-dossier`, which `snapshots-again` made stale"),
    ),  # fmt: skip
)


def control_failures(controls: Sequence[Control] = CONTROLS) -> list[str]:
    out = []
    for control in controls:
        found = violations(control.order)
        for want in control.expect:
            if not any(want in line for line in found):
                out.append(f"control `{control.key}` did not fire: no violation contains {want!r} (got {found or 'none'})")
    return out


def table_errors() -> list[str]:
    """The tables agree with each other: every record is retaken by a phase of the order, every
    key a phase names exists, no phase writes a file of a record it does not retake."""
    out = []
    retaken = {key for phase in ORDER for key in phase.retakes}
    out += [f"record `{r.key}` is retaken by no phase of the order" for r in RECORDS if r.key not in retaken]
    for phase in ORDER:
        out += [f"phase `{phase.key}` names `{key}`, which is not a record" for key in (*phase.retakes, *phase.requires) if key not in BY_RECORD]
        for write in phase.writes:
            owners = [r.key for r in RECORDS if _bare(write) in r.files]
            if owners and not set(owners) & set(phase.retakes) and phase.key != "ci-runs-record":
                out.append(f"phase `{phase.key}` writes {write}, a file of `{owners[0]}`, and does not retake it")
    out += push_gate_table_errors()
    return out


# --- what a change costs --------------------------------------------------------------------------


def impact(paths: Iterable[str], order: Sequence[Phase] = ORDER) -> dict[str, Any]:
    """Pure. The records a change to `paths` makes stale, and every phase that then has to run
    again, in order: a phase that retakes a stale record writes, and its writes are followed.
    Paths, not bytes: a hit says the record reads that file, not that its bytes moved it."""
    paths = sorted(set(paths))
    direct = {r.key: [p for p in paths if hits(r, p)] for r in RECORDS}
    direct = {k: v for k, v in direct.items() if v}
    stale = set(direct)
    redo: list[str] = []
    for phase in order:
        if not set(phase.retakes) & stale:
            continue
        redo.append(phase.key)
        for write in phase.writes:
            stale |= {r.key for r in RECORDS if r.key not in phase.retakes and hits(r, write)}
    first = redo[0] if redo else None
    pushes = [p.key for p in order if p.push and first and [q.key for q in order].index(p.key) > [q.key for q in order].index(first)]
    return {"paths": paths, "stale_directly": direct, "stale": [r.key for r in RECORDS if r.key in stale], "redo": redo, "pushes_after": pushes}


# --- the ledger before the absence record ---------------------------------------------------------


def ledger_settled(snapshot: dict[str, Any], ledger: dict[str, Any], branch: str | None, pushed_tip: str | None) -> list[str]:
    """Pure. Why the ledger cannot yet be the one a closed head carries. After the absence
    record no commit may touch the ledger, so before it: every red run the run record lists is
    in the ledger; no run the record lists is unfinished (it could end red, and the close's
    retake would list it); and the record lists a finished run of the commit this branch was
    last pushed at, the red head the snapshots were taken on. `branch` and `pushed_tip` are
    None where the checkout cannot say; the questions that need them are then not asked, and
    the caller says so. Necessary, not sufficient: a run rerun on GitHub, or a branch the record
    names pushed again before the close, is seen only by the close's retake."""
    held = {int(r["run_id"]) for r in ledger.get("red_runs") or []}
    out = []
    for name, record in (snapshot.get("branches") or {}).items():
        for run in record.get("runs") or []:
            where = f"run {run['id']} on {str(run['head_sha'])[:12]} ({name})"
            if run.get("status") != "completed":
                out.append(f"{where} had not finished when the record was taken: retake the record (`make ci-runs-all`) when it has")
            elif run.get("conclusion") != "success" and int(run["id"]) not in held:
                out.append(f"{where} concluded `{run.get('conclusion')}` and is not in the ledger: `make ci-red-history`")
    if branch is not None:
        runs = ((snapshot.get("branches") or {}).get(branch) or {}).get("runs")
        if runs is None:
            out.append(f"the run record does not name `{branch}`: its pushed heads' runs are not in view (`make ci-runs-all BRANCH={branch}`)")
        elif pushed_tip is not None and not any(run.get("head_sha") == pushed_tip and run.get("status") == "completed" for run in runs):
            out.append(f"the run record lists no finished run of {pushed_tip[:12]}, the commit `{branch}` was last pushed at: wait for it, then `make ci-runs-all BRANCH={branch}`")
    return out


# --- this checkout --------------------------------------------------------------------------------


def _git(root: Path, *args: str) -> str | None:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _ask(root: Path, *argv: str) -> tuple[int, str]:
    done = subprocess.run([sys.executable, *argv], cwd=root, capture_output=True, text=True, check=False)
    lines = [line.strip() for line in (done.stdout + done.stderr).splitlines() if line.strip()]
    return done.returncode, (lines[-1][:260] if lines else "")


def pushed_tip(root: Path, branch: str | None) -> str | None:
    """The commit the clone's remote-tracking ref of `branch` names: what the last fetch or push saw."""
    return _git(root, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}") if branch else None


def standings(root: Path) -> dict[str, list[str]]:
    """Why each record is not of this checkout, by the gate that holds it. Offline; writes nothing."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import waiver_rehearsal_chain as wrc  # here: it imports the waiver scripts, which `check` and `impact` do not need

    problems, _ = wrc.detect(root)
    out: dict[str, list[str]] = {key: list(problems.get(key, [])) for key in ALL_RECORDS if key in problems}
    said = STANDING_SAYS
    said.clear()
    branch = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    snapshot = json.loads((root / RUN_RECORD[0]).read_text())
    ledger = json.loads((root / LEDGER[0]).read_text())
    out["ci-red-ledger"] = ledger_settled(snapshot, ledger, branch, pushed_tip(root, branch))
    code, last = _ask(root, "scripts/ci_red_history.py", "--check", "--strict")
    if code != 0:
        out["ci-red-ledger"].append(f"`make check-ci-red-history STRICT=1` exits {code}: {last}")
    evaluated = set(out)
    for key, argv in (
        ("waiver-owner-package", ("scripts/waiver_owner_decision_package.py", "--check")),
        ("paper-read-accounts", ("scripts/paper_rc_reconcile.py", "--accounts", "--close")),
        ("held-run-owner-packet", ("scripts/ci_held_owner_packet.py", "--check")),
        ("owner-decision-dossier", ("scripts/owner_decision_dossier.py", "--check")),
        ("close-integration-checklist", ("scripts/close_integration_checklist.py", "check")),
        ("close-verifier-adversarial-audit", ("scripts/close_verifier_adversarial_audit.py", "--check")),
        ("privacy-absence", ("scripts/privacy_receipt.py", "close-plan")),
        ("ci-run-record", ("scripts/ci_record_close.py", "--check")),
    ):
        code, last = _ask(root, *argv)
        out[key] = [] if code == 0 else [f"`python3 {' '.join(argv)}` exits {code}: {last}"]
        evaluated.add(key)
        if key == "paper-read-accounts":
            said[key] = last
    # Exact blocker evidence, not silence: a record no gate evaluated cannot admit anything.
    # Admission is positive evidence of freshness, so an unevaluated record is reported as a
    # blocker rather than passed by default.
    for key in ALL_RECORDS:
        if key not in evaluated:
            out[key] = [f"no gate evaluated `{key}` for this checkout: the close may not advance on silence"]
    return {key: out.get(key, []) for key in ALL_RECORDS}


def procedural_generated_rows(root: Path) -> list[dict[str, Any]]:
    """Offline freshness rows for generated close-evidence artifacts outside the record table.

    Each row is produced by that artifact's own check, never by a simpler proxy here. A string
    `stands` field is deliberate: the machine-readable push report needs no JSON boolean.
    """
    rows: list[dict[str, Any]] = []
    for key, argv, retake in PROCEDURAL_GENERATED_CHECKS:
        code, last = _ask(root, *argv)
        why = [] if code == 0 else [f"`python3 {' '.join(argv)}` exits {code}: {last}"]
        rows.append({"check": key, "command": " ".join(argv), "retake": retake, "stands": "yes" if code == 0 else "no", "why_not": why})
    return rows


# What a gate printed for a record that stands, where "of this checkout" alone would say too
# little: the page accounts stand when they are honest, which a stale candidate record and a
# count of no read by a person both are. Filled by `standings`, printed by `print_status`.
STANDING_SAYS: dict[str, str] = {}


def next_phase(stale: dict[str, list[str]], order: Sequence[Phase] = ORDER) -> Phase | None:
    """The first phase of the order that retakes a record which is not of this checkout."""
    return next((p for p in order if any(stale.get(key) for key in p.retakes)), None)


def push_report(root: Path, push_key: str) -> dict[str, Any]:
    """The executable admission report for one push. Offline and writes nothing.

    The report is machine-readable but intentionally uses `stands` as the strings `yes`/`no`
    rather than JSON booleans, in the same style as the owner dossier: it is operational
    evidence, not a registered record, and no boolean is needed. `standings` asks each record's
    own gate; this function does not restate freshness with a weaker rule of its own.
    """
    stale = standings(root)
    procedural = procedural_generated_rows(root)
    refusals = push_refusals(stale, push_key, procedural)
    rows = [
        {
            "record": key,
            "stands": "no" if stale.get(key) else "yes",
            "why_not": list(stale.get(key, [])),
        }
        for key in PUSH_GATE_RECORDS[push_key]
    ]
    return {
        "schema": "vernier.close-push-admission/1",
        "push": push_key,
        "branch": _git(root, "symbolic-ref", "--short", "-q", "HEAD"),
        "head": _git(root, "rev-parse", "HEAD"),
        "required_records": rows,
        "procedural_generated_artifacts": procedural,
        "refusals": refusals,
        "admission": "refused" if refusals else "admitted",
        "rule": (
            "push-1 may carry the dated snapshots, their continuity record and the owner dossier stale because "
            "they cannot describe the head before it exists; push-2 and push-3 may not carry any required generated record stale"
        ),
    }


def print_push_check(root: Path, push_key: str, *, as_json: bool = False) -> int:
    """Print `push_report`; exit 1 exactly when the push is refused."""
    report = push_report(root, push_key)
    if as_json:
        print(json.dumps(report, indent=1, sort_keys=True))
    elif report["refusals"]:
        print(f"close-push-check {push_key}: REFUSING")
        for refusal in report["refusals"]:
            print(f"  {refusal}")
    else:
        print(f"close-push-check {push_key}: admitted; {len(report['required_records'])} required record(s) stand")
    return 1 if report["refusals"] else 0


def print_status(root: Path) -> int:
    stale = standings(root)
    for key in ALL_RECORDS:
        print(f"  {key}: {'; '.join(stale[key]) or 'of this checkout'}" + (f" ({STANDING_SAYS[key]})" if key in STANDING_SAYS and not stale[key] else ""))
    phase = next_phase(stale)
    if phase is None:
        print("close-chain: every record stands. The closed-head checks: " + CLOSED.command)
        return 0
    behind = [key for key in ALL_RECORDS if stale[key]]
    later = [p.key for p in ORDER[[q.key for q in ORDER].index(phase.key) + 1 :]]
    print(f"close-chain: {len(behind)} record(s) not of this checkout. Next: `{phase.key}`: {phase.command}" + (f" ({phase.what})" if phase.what else ""))
    print(f"  then, in order: {', '.join(later)}")
    held_early = [key for key in ("privacy-absence", "paper-stamp", "ci-run-record") if not stale[key] and phase.key not in ("privacy-absence", "paper-stamp", "ci-record-close", "ci-record-close-stamp")]
    if held_early:
        print(f"  {', '.join(held_early)} stand(s) now and will not after `{phase.key}` is committed: each is retaken in its place below, not kept.")
    return 1


# --- the page -------------------------------------------------------------------------------------


def _cell(items: Iterable[str]) -> str:
    return ", ".join(f"`{i}`" for i in items) or "-"


def render() -> str:
    lines = [
        "# The close of an integration, as one order",
        "",
        "Generated by `python3 scripts/close_chain.py render --write` from the tables in that script; do not edit. It holds no measurement and observes nothing: it is the order, the reason for each position, and the orders that are refused. `make check-close-chain` (and `tests/test_close_chain.py` inside `make test`) holds this page to the tables, the tables to the gates they stand for, and every refused order to its refusal.",
        "",
        "## Why one table",
        "",
        *[line for line in (__doc__ or "").split("\n\n", 1)[1].split("\nThe model.")[0].splitlines()],
        "",
        "## The order",
        "",
        "| # | Phase | Command | Retakes | Needs standing | Note |",
        "|---|---|---|---|---|---|",
    ]
    for n, p in enumerate(ORDER, 1):
        need = _cell(p.requires) if len(p.requires) < len(ALL_RECORDS) else "every record"
        note = "; ".join(x for x in ("HEAD pushed, no commit since" if p.pushed else "", p.what) if x)
        lines.append(f"| {n} | `{p.key}` | {p.command if p.command.startswith(('merges', '(')) else '`' + p.command + '`'} | {_cell(p.retakes)} | {need} | {note} |")
    lines += [
        "",
        "Three pushes: the head the snapshots are taken on (red on GitHub by construction: the snapshots are stale on it), the candidate, and the closed head. A hosted run of the candidate that ends red sends the order back to `content` for the fix, and to `ci-runs-record` and `ci-red-ledger` for that run, before a new absence record: the ledger cannot be touched after it.",
        "",
        "Push admission is executable, not memory. `python3 scripts/close_chain.py push-check push-1` requires only the records that can be of the snapshot head; it deliberately does not require the two dated snapshots, their continuity record or the owner dossier, which cannot describe that head before it exists. `push-check push-2` requires those post-snapshot records too, together with the settled ledger, privacy absence record and paper stamp. `push-check push-3` requires every record. The first admission set is an exception caused by commit ordering, not a licence for a later push to carry the same staleness. Every admission also asks the close-integration checklist and adversarial-audit freshness checks; the close automation retakes both immediately after the red ledger, before the offline settlement gate and privacy absence record.",
        "",
        "## The records",
        "",
        "| Record | Files | A change here makes it stale | Tolerated | Gate | Why |",
        "|---|---|---|---|---|---|",
    ]
    for r in RECORDS:
        lines.append(f"| `{r.key}` | {_cell(r.files)} | {_cell(r.reads)} | {_cell(r.tolerates)} | `{r.gate}` | {r.why} |")
    lines += [
        "",
        "The lists of paths err wide: a listed path may leave the record current (an edit below the removal's passage, a result file the export does not stage). `#part` names a write narrower than its file: the handoff's generated status block, the stamp's revision line, the run record as the close retakes it.",
        "",
        "## Orders that are refused",
        "",
        "Each is walked by `violations` and must be refused with the lines shown; `check` fails when one is not.",
        "",
    ]
    for c in CONTROLS:
        lines.append(f"- **`{c.key}`**: {c.what}.")
        found = violations(c.order)
        lines += [f"  - {next((line for line in found if want in line), 'NOT REFUSED: ' + want)}" for want in c.expect]
    lines += [
        "",
        "## Commands",
        "",
        "```",
        "make check-close-chain                 # offline, pure: the order is clean, every refused order is refused, this page is current",
        "make close-chain-status                # offline, writes nothing: which record is not of this checkout, and the next phase",
        "make close-push-check PUSH=push-2      # offline, writes nothing: refuse the push if a required generated record is stale",
        "make close-chain-impact SINCE=<rev>    # offline: which records the commits since <rev> make stale, and the phases to run again",
        "make check-paper-read-accounts         # offline, in validate: the page accounts are what the committed records give (CLOSE=1 refuses a clone that cannot compare)",
        "```",
        "",
        "## Limits",
        "",
        "- The walk is over paths and declared tables. It proves that this order has no step that undoes an earlier one under those tables; it does not run a step.",
        "- `ledger_settled` is necessary, not sufficient: a run rerun on GitHub, or a named branch pushed again between the ledger and the close, is seen only by the close's retake. If that retake lists a red run the ledger lacks, the head is not closed under `STRICT=1`, and the way back is the ledger, a new absence record, the stamp and a new candidate.",
        "- The commits a close makes are pushed and have a run the record cannot show; the next close records it (`scripts/ci_record_close.py`).",
        "- `paper-read-accounts` stands when the page accounts are what the committed records give. That is a statement about files, not about the paper: a stale candidate record stands when every file calls it stale, and the accounts stand with no page read by a person, which they then say. A program's read of a page is counted by a text digest and is by a program of the kind that wrote most of the text. No phase of this order is a person's read and none can be: that enters the ledger as the person's own attestation (`docs/PAPER-READ.md`).",
        "- No real close has been run through this table. The integration's is the first.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, default=_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("status")
    push = sub.add_parser("push-check")
    push.add_argument("push", choices=tuple(PUSH_GATE_RECORDS))
    push.add_argument("--json", action="store_true")
    imp = sub.add_parser("impact")
    imp.add_argument("paths", nargs="*")
    imp.add_argument("--since", default=None)
    imp.add_argument("--json", action="store_true")
    ren = sub.add_parser("render")
    ren.add_argument("--write", action="store_true")
    ren.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.command == "check":
        errors = table_errors() + [f"the order is refused: {v}" for v in violations(ORDER)] + control_failures()
        if not (root / DOC).is_file() or (root / DOC).read_text() != render():
            errors.append(f"{DOC} is not what `python3 scripts/close_chain.py render --write` writes now")
        for error in errors:
            print(f"close-chain: {error}", file=sys.stderr)
        print(f"close-chain check: {'FAIL' if errors else f'ok ({len(ORDER)} phases, {len(RECORDS)} records, no phase undoes an earlier one; {len(CONTROLS)} refused orders, each refused)'}")
        return 1 if errors else 0
    if args.command == "status":
        return print_status(root)
    if args.command == "push-check":
        return print_push_check(root, args.push, as_json=args.json)
    if args.command == "impact":
        paths = list(args.paths)
        if args.since:
            listed = _git(root, "diff", "--name-only", args.since, "HEAD")
            if listed is None:
                print(f"close-chain: `{args.since}` is not a revision of this clone", file=sys.stderr)
                return 2
            paths += listed.splitlines()
        result = impact(paths)
        if args.json:
            print(json.dumps(result, indent=1))
        else:
            for key, why in result["stale_directly"].items():
                print(f"  {key}: reads {', '.join(why[:4])}" + (f" and {len(why) - 4} more" if len(why) > 4 else ""))
            print(f"close-chain: {len(result['paths'])} path(s); run again, in order: {', '.join(result['redo']) or 'nothing'}" + (f"; pushes after: {', '.join(result['pushes_after'])}" if result["pushes_after"] else ""))
        return 1 if result["redo"] else 0
    text = render()
    if args.write:
        (root / DOC).write_text(text)
        return 0
    if args.check:
        ok = (root / DOC).is_file() and (root / DOC).read_text() == text
        print(f"{DOC}: {'current' if ok else 'not the rendering of scripts/close_chain.py'}")
        return 0 if ok else 1
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
