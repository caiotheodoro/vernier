"""The close of an integration as one order (`scripts/close_chain.py`, `docs/CLOSE-CHAIN.md`).

Three kinds of test. The walk: the order is clean and each refused order is refused for its
reason. The tables: each list of paths is held to the script or the committed record it stands
for, so the walk is about this repository. The gates: in scratch repositories the two gates of
a closed head refuse a ledger commit, which is the circle the order avoids."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import ci_record_close as crc  # noqa: E402
import ci_red_history as red  # noqa: E402
import close_chain as cc  # noqa: E402
import history_waiver_cleanup as hwc  # noqa: E402
import hf_plan_continuity as hpc  # noqa: E402
import privacy_receipt as pr  # noqa: E402
import secret_scan  # noqa: E402
import snapshot_freshness as sf  # noqa: E402
import waiver_owner_decision_package as wodp  # noqa: E402
import waiver_rehearsal_chain as wrc  # noqa: E402

# --- the walk -------------------------------------------------------------------------------------


def test_the_order_has_no_phase_that_undoes_an_earlier_one_and_the_tables_agree() -> None:
    assert cc.table_errors() == []
    assert cc.violations(cc.ORDER) == []


@pytest.mark.parametrize("control", cc.CONTROLS, ids=lambda c: c.key)
def test_each_refused_order_is_refused_for_its_reason(control: cc.Control) -> None:
    found = cc.violations(control.order)
    assert found, control.key
    for want in control.expect:
        assert any(want in line for line in found), (control.key, want, found)
    assert cc.control_failures([control]) == []


def test_a_control_that_expects_what_the_walk_does_not_say_is_reported() -> None:
    lying = dataclasses.replace(cc.CONTROLS[0], order=cc.ORDER)
    assert any("did not fire" in line for line in cc.control_failures([lying]))


def test_every_single_displacement_of_a_writing_phase_is_refused_or_is_a_known_free_move() -> None:
    """Move each phase that retakes a record to every other position. A move the walk accepts
    must be one of the few that are in fact free; anything else accepted would be a hole."""
    keys = [p.key for p in cc.ORDER]
    free = set()
    for phase in cc.ORDER:
        if not phase.retakes:
            continue
        for after in keys:
            if after in (phase.key, keys[keys.index(phase.key) - 1]):
                continue
            if not cc.violations(cc._moved(cc.ORDER, phase.key, after)):
                free.add((phase.key, after))
    # The first stamp is free everywhere in the walk, because the close retakes the stamp: it is
    # in the order for the pushed candidate's footer, not for the closed head. Apart from it, the
    # free moves are offline records with no reader among the phases they pass. The rehearsals and
    # the waiver owner package are not free across push-1: the pushed head is expected to validate
    # with them current, and only the dated snapshots are allowed to be stale on it. The plan
    # continuity record is no longer free across the run-record phases, because the owner dossier
    # hash-pins it and must be retaken after it.
    assert {move for move in free if move[0] != "paper-stamp"} == {
        ("space-stats", "removal-patch"),
        # the page accounts and the Space's counts read nothing of each other, and the removal patch may
        # trade places with the counts as before. The patch before the page accounts is no longer free
        # (`("removal-patch", "content")` was, when nothing after `content` wrote the handoff).
        ("space-stats", "content"),
        ("paper-read-accounts", "space-stats"),
        ("removal-patch", "paper-read-accounts"),
        ("privacy-absence", "paper-stamp"),
        # `close-runs-settled` writes nothing and retakes no record, so this walk lets an offline
        # record pass it. The checklist regeneration and the post-ledger audit retake are
        # independent renderings of the settled ledger: the walk lets them trade places with each
        # other and with the write-free settled gate, but not cross the ledger before them or the
        # absence record after them. The executable checklist pins the canonical stricter order
        # inside that envelope (`close_integration_checklist.ORDERING_INVARIANTS`).
        ("close-integration-checklist", "ci-red-ledger"),
        ("close-integration-checklist", "close-verifier-adversarial-audit-after-ledger"),
        ("close-verifier-adversarial-audit-after-ledger", "close-integration-checklist"),
        ("close-verifier-adversarial-audit-after-ledger", "close-runs-settled"),
        # The adversarial audit reads the held-run owner packet's rehearsal and program, so since
        # the packet became a close record the audit may no longer trade places with the offline
        # records before it: moved earlier it would be taken before the packet and made stale by
        # the packet's writes. The runbook and the waiver owner package may still cross it the
        # other way, because neither writes anything the audit reads.
        # The owner dossier may move across the run-record, ledger, ledger-moved artifacts and
        # offline settled gate, whose writes it does not read — but only later, never earlier
        # than the snapshots and continuity record it hash-pins, and never across the privacy
        # absence record that requires it.
        ("owner-decision-dossier", "ci-runs-record"),
        ("owner-decision-dossier", "ci-red-ledger"),
        ("owner-decision-dossier", "close-verifier-adversarial-audit-after-ledger"),
        ("owner-decision-dossier", "close-runs-settled"),
        ("owner-decision-dossier", "close-integration-checklist"),
        # The owner package reads the post-delete rehearsal, not the runbook's own record, so the
        # package, audit and runbook may trade places before push-1. The stricter push-1 requirement
        # means none is free across that push or at any later point in the order.
        ("runbook-rehearsal", "close-verifier-adversarial-audit"),
        ("runbook-rehearsal", "waiver-owner-package"),
        ("waiver-owner-package", "close-verifier-adversarial-audit"),
        ("waiver-owner-package", "post-delete-rehearsal"),
        # The held-run owner packet reads none of the waiver chain's writes and none of the waiver
        # chain reads its files, so it is free across the other offline pre-push records in both
        # directions. It is not free across the pre-push adversarial audit forward (the audit reads
        # the rehearsal and the packet program, so the audit must be retaken after it), not free
        # across push-1 (push-1 admission requires it standing), and never free across the owner
        # dossier that byte-pins it. The canonical position inside this envelope — after the waiver
        # owner package, before the audit — is pinned by the executable checklist.
        ("held-run-owner-packet", "content"),
        ("held-run-owner-packet", "paper-read-accounts"),
        ("held-run-owner-packet", "space-stats"),
        ("held-run-owner-packet", "removal-patch"),
        ("held-run-owner-packet", "post-delete-rehearsal"),
        ("held-run-owner-packet", "runbook-rehearsal"),
        ("runbook-rehearsal", "held-run-owner-packet"),
        ("waiver-owner-package", "held-run-owner-packet"),
    }, sorted(free)


def test_a_tolerance_removed_is_a_violation_so_no_tolerance_is_idle() -> None:
    for record in cc.RECORDS:
        for tolerated in record.tolerates:
            if (record.key, tolerated) == ("ci-run-record", cc.HANDOFF_BLOCK):
                continue  # the gate's own rule (`tree_delta_reasons`); the order writes the block with the record, never after it
            narrowed = [dataclasses.replace(r, tolerates=tuple(t for t in r.tolerates if t != tolerated)) if r.key == record.key else r for r in cc.RECORDS]
            assert cc.violations(cc.ORDER, narrowed), (record.key, tolerated)


def test_impact_follows_a_retake_to_what_it_writes() -> None:
    entry = cc.impact(["docs/DECISIONS.md"])
    # the page accounts read the decision log (a read in the ledger names its entry), and their phase
    # rewrites the handoff's statement about the candidate record, so the removal patch follows
    assert entry["redo"][:8] == ["paper-read-accounts", "space-stats", "removal-patch", "post-delete-rehearsal", "runbook-rehearsal", "waiver-owner-package", "close-verifier-adversarial-audit", "snapshots"]
    assert "close-verifier-adversarial-audit-after-ledger" in entry["redo"]
    assert {"hf-plan", "availability"} <= set(entry["stale"]) and "hf-plan" not in entry["stale_directly"]
    assert entry["pushes_after"] == ["push-1", "push-2", "push-3"]
    ledger = cc.impact([cc.LEDGER[0]])
    assert ledger["redo"] == ["close-verifier-adversarial-audit", "close-verifier-adversarial-audit-after-ledger", "close-integration-checklist", "privacy-absence", "paper-stamp", "ci-record-close", "ci-record-close-stamp"]
    assert cc.impact([cc.HANDOFF_BLOCK])["stale_directly"].keys() == {"paper-stamp"}
    assert "removal-patch" in cc.impact([cc.HANDOFF])["stale_directly"]
    assert cc.impact([])["redo"] == []


# --- the tables, held to what they stand for ------------------------------------------------------


def test_the_owner_package_is_a_close_record_and_reads_the_rehearsal_not_the_runbook_record() -> None:
    """B2 of the fifteenth verifier: a post-delete rehearsal silently staled the owner package.
    The dependency is exact, not decorative: the package reads the rehearsal JSON and the waiver
    evidence files, and it does not read the runbook rehearsal's owner-check files."""
    import waiver_owner_decision_package as wodp

    record = cc.BY_RECORD["waiver-owner-package"]
    phase = next(p for p in cc.ORDER if p.key == "waiver-owner-package")
    assert cc.WAIVER_OWNER_PACKAGE == (wodp.RECORD, wodp.RENDERING) == record.files == phase.writes
    assert tuple(wodp.EVIDENCE) == cc.WAIVER_OWNER_EVIDENCE
    assert wodp.W19_FAILED in cc.WAIVER_OWNER_EVIDENCE, "the preserved wave-19 negative rehearsal evidence is part of the close dependency, not only prose"
    assert wodp.W21_FAILED in cc.WAIVER_OWNER_EVIDENCE, "the preserved first wave-21 negative rehearsal evidence is part of the close dependency, not only prose"
    assert wodp.W22_FAILED in cc.WAIVER_OWNER_EVIDENCE, "the preserved wave-22 negative retake evidence is part of the close dependency, not only prose"
    assert wodp.W23_FAILED in cc.WAIVER_OWNER_EVIDENCE, "the preserved wave-23 negative retake evidence is part of the close dependency, not only prose"
    assert all(path in record.reads for path in wodp.EVIDENCE)
    assert not set(cc.OWNER) & set(wodp.EVIDENCE)
    assert phase.retakes == ("waiver-owner-package",) and phase.requires == ("post-delete-rehearsal",)
    impact = cc.impact([wodp.LIVE_RECORD])
    assert "waiver-owner-package" in impact["stale_directly"]
    assert impact["redo"][:2] == ["runbook-rehearsal", "waiver-owner-package"]


def test_the_owner_decision_dossier_is_a_post_snapshot_close_record_without_a_privacy_hash_circle() -> None:
    """B4 of the sixteenth verifier: the dossier must be retaken after the snapshots, but it
    cannot byte-pin the absence record that the close itself later rewrites."""
    import owner_decision_dossier as odd

    record = cc.BY_RECORD["owner-decision-dossier"]
    phase = next(p for p in cc.ORDER if p.key == "owner-decision-dossier")
    keys = [p.key for p in cc.ORDER]
    assert cc.OWNER_DOSSIER == (odd.RECORD, odd.RENDERED) == record.files == phase.writes
    assert phase.command == "make owner-decision-dossier" and phase.retakes == ("owner-decision-dossier",)
    assert keys.index("hf-plan-continuity") < keys.index("owner-decision-dossier") < keys.index("ci-runs-record") < keys.index("privacy-absence")
    assert "owner-decision-dossier" in cc.VALIDATE_HELD and "owner-decision-dossier" not in cc.PRE_PUSH_VALIDATE_HELD
    for rel in (odd.HF_PLAN, odd.HF_CONTINUITY, odd.AVAILABILITY, "scripts/owner_decision_dossier.py"):
        assert cc.hits(record, rel), rel
    assert not cc.hits(record, odd.PRIVACY_ABSENCE)
    assert odd.PRIVACY_ABSENCE not in {row["file"] for row in odd.evidence_files(_ROOT)}
    semantic = _record_semantic_inputs()
    assert semantic and semantic[0]["file"] == odd.PRIVACY_ABSENCE


def _record_semantic_inputs() -> list[dict[str, object]]:
    import json
    import owner_decision_dossier as odd

    loaded = json.loads((_ROOT / odd.RECORD).read_text())
    return list(loaded["semantic_inputs_not_byte_pinned"])


def test_the_ledger_moved_close_artifacts_are_records_retaken_between_ledger_and_the_absence_record() -> None:
    """Wave-18 verifier B2: the ledger commit cannot leave the checklist/audit stale with no owner."""
    keys = [p.key for p in cc.ORDER]
    # The checklist: one record, one post-settlement regeneration phase. It is of the settled
    # ledger, so it stands between the write-free settlement gate and the absence record.
    record = cc.BY_RECORD["close-integration-checklist"]
    phase = next(p for p in cc.ORDER if p.key == "close-integration-checklist")
    assert record.files == cc.CHECKLIST == phase.writes
    assert phase.retakes == ("close-integration-checklist",) and phase.requires == ("ci-red-ledger",)
    assert record.gate == "make check-close-integration-checklist"
    assert cc.RUN_RECORD[0] in record.reads and cc.LEDGER[0] in record.reads
    assert keys.index("ci-red-ledger") < keys.index("close-runs-settled") < keys.index("close-integration-checklist") < keys.index("privacy-absence")
    # The audit: one record, two phases — a cheap pre-push currency proof and the post-ledger
    # retake that carries it across the ledger move. Both write the same artifact.
    audit_record = cc.BY_RECORD["close-verifier-adversarial-audit"]
    pre_push = next(p for p in cc.ORDER if p.key == "close-verifier-adversarial-audit")
    after_ledger = next(p for p in cc.ORDER if p.key == "close-verifier-adversarial-audit-after-ledger")
    assert audit_record.files == cc.ADVERSARIAL_AUDIT == pre_push.writes == after_ledger.writes
    assert pre_push.retakes == after_ledger.retakes == ("close-verifier-adversarial-audit",)
    assert after_ledger.requires == ("ci-red-ledger",)
    assert audit_record.gate == "make check-close-verifier-adversarial-audit"
    assert cc.RUN_RECORD[0] in audit_record.reads and cc.LEDGER[0] in audit_record.reads
    assert keys.index(pre_push.key) < keys.index("push-1")
    assert keys.index("ci-red-ledger") < keys.index("close-verifier-adversarial-audit-after-ledger") < keys.index("close-runs-settled") < keys.index("privacy-absence")
    absence = next(p for p in cc.ORDER if p.key == "privacy-absence")
    assert {"close-integration-checklist", "close-verifier-adversarial-audit"} <= set(absence.requires)
    assert "ledger-moved-artifacts-never-retaken" in {control.key for control in cc.CONTROLS}
    assert "ledger-moved-artifacts-before-the-ledger" in {control.key for control in cc.CONTROLS}
    assert "ledger-retaken-after-its-moved-artifacts" in {control.key for control in cc.CONTROLS}
    # The close's green-only run-record retake adds no red row, so both artifacts tolerate it;
    # prose in the handoff is never tolerated.
    for key in ("close-integration-checklist", "close-verifier-adversarial-audit"):
        rec = cc.BY_RECORD[key]
        assert cc.RUN_RECORD_AT_CLOSE[0] in rec.tolerates
        assert cc.HANDOFF not in rec.tolerates


def test_the_ledger_moved_artifact_read_tables_name_their_real_inputs() -> None:
    import close_integration_checklist as cic
    import close_verifier_adversarial_audit as cva

    checklist = cc.BY_RECORD["close-integration-checklist"]
    assert cc.CHECKLIST == (cic.OUT_JSON, cic.OUT_MD)
    for rel in (cic.CI_RUNS, cic.CI_RED, cic.W16_REHEARSAL, "scripts/close_integration_checklist.py", "scripts/close_endgame.py", "scripts/close_chain.py"):
        assert cc.hits(checklist, rel), rel
    audit_record = cc.BY_RECORD["close-verifier-adversarial-audit"]
    assert cc.ADVERSARIAL_AUDIT == (cva.OUT_JSON, cva.OUT_MD)
    for rel in (cva.INPUT, cva.CI_RUNS, cva.CI_RED, cva.HANDOFF, cva.FUZZ, cva.FUZZ_BASELINE, cva.FUZZ_RULES_1_22, "scripts/close_verifier_adversarial_audit.py"):
        assert cc.hits(audit_record, rel), rel


def test_close_chain_status_asks_the_owner_packages_own_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """A record in the order is not evidence while `status` merely assumes it stands."""
    calls: list[tuple[str, ...]] = []

    def ask(root: Path, *argv: str) -> tuple[int, str]:
        calls.append(argv)
        return 0, ""

    monkeypatch.setattr(cc, "_ask", ask)
    found = cc.standings(_ROOT)
    assert ("scripts/waiver_owner_decision_package.py", "--check") in calls
    assert found["waiver-owner-package"] == []
    assert ("scripts/ci_held_owner_packet.py", "--check") in calls
    assert found["held-run-owner-packet"] == []


def test_close_chain_status_never_passes_an_unevaluated_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exact blocker evidence, not silence: a record no gate evaluated is a blocker, because
    admission is positive evidence of freshness. Remove the packet's gate and its standing must
    be a refusal, never a default pass."""
    monkeypatch.setattr(cc, "_ask", lambda root, *argv: (0, ""))
    found = cc.standings(_ROOT)
    # every close record is covered by the waiver chain's detect or an explicit gate above:
    # none may fall through to the default
    assert not any("no gate evaluated" in reason for reasons in found.values() for reason in reasons), found

    monkeypatch.setattr(cc, "ALL_RECORDS", tuple((*cc.ALL_RECORDS, "a-record-nothing-evaluates")))
    try:
        found = cc.standings(_ROOT)
    finally:
        monkeypatch.undo()
    assert found["a-record-nothing-evaluates"] == ["no gate evaluated `a-record-nothing-evaluates` for this checkout: the close may not advance on silence"]


def test_the_held_run_owner_packet_is_a_close_record_ordered_before_the_audit_and_dossier() -> None:
    """The wave-24 verifier's open `B2:held-run-history-rehearsal-stale` item: the packet was a
    dependency of the audit and the dossier with no close-order position of its own, so nothing
    machine-readable said when its lawful retake is. The record's files and reads are the packet
    module's own constants, and the walk refuses its retake after the audit, after the dossier,
    or never."""
    import ci_held_owner_packet as hop
    import dinov2_observations as obs

    record = cc.BY_RECORD["held-run-owner-packet"]
    phase = next(p for p in cc.ORDER if p.key == "held-run-owner-packet")
    keys = [p.key for p in cc.ORDER]
    assert record.files == phase.writes == cc.HELD_PACKET == (hop.RECORD, hop.RECEIPT, hop.REHEARSAL, hop.RENDERING)
    assert tuple(hop.REHEARSAL_INPUT_FILES) == tuple(path for path in cc.HELD_PACKET_READS if path.startswith("scripts/"))
    assert obs.TOLERANCE_SOURCE in hop.REHEARSAL_INPUT_FILES and obs.TOLERANCE_SOURCE in record.reads
    assert obs.HELD_DIR + "/**" in record.reads and obs.OBSERVATIONS_DIR + "/ci-runs/**" in record.reads
    # the run record and the evidence archive are deliberately not reads: the packet's design
    # keeps what moves with every integration out of the stored bytes, so the close's run-record
    # retake cannot circle back into it
    assert "docs/CI-RUNS.json" not in record.reads and not any(path.startswith("docs/archive") for path in record.reads)
    assert keys.index("waiver-owner-package") < keys.index("held-run-owner-packet") < keys.index("close-verifier-adversarial-audit") < keys.index("push-1")
    assert keys.index("held-run-owner-packet") < keys.index("owner-decision-dossier")
    dossier = next(p for p in cc.ORDER if p.key == "owner-decision-dossier")
    assert "held-run-owner-packet" in dossier.requires
    # the audit and the dossier read the packet, in both directions of the boundary
    audit_record = cc.BY_RECORD["close-verifier-adversarial-audit"]
    assert cc.hits(audit_record, hop.REHEARSAL) and cc.hits(audit_record, "scripts/ci_held_owner_packet.py")
    dossier_record = cc.BY_RECORD["owner-decision-dossier"]
    assert cc.hits(dossier_record, hop.REHEARSAL) and cc.hits(dossier_record, hop.RECORD)
    # admission: required before the first push (it can be of this checkout offline), at the
    # candidate, and at the closed head; never excused like the dated snapshots
    assert "held-run-owner-packet" in cc.PRE_PUSH_VALIDATE_HELD and "held-run-owner-packet" in cc.VALIDATE_HELD
    assert "held-run-owner-packet" not in cc.SNAPSHOT_ORDERED_RECORDS
    assert "held-run-owner-packet" in cc.PUSH_GATE_RECORDS["push-2"] and "held-run-owner-packet" in cc.PUSH_GATE_RECORDS["push-3"]
    refused = {c.key for c in cc.CONTROLS}
    assert {"owner-packet-after-the-pre-push-audit", "owner-packet-after-the-dossier", "owner-packet-never-retaken", "snapshots-retaken-after-the-dossier"} <= refused


def test_the_close_writes_are_the_residue_both_closed_head_gates_tolerate() -> None:
    bare = {cc._bare(p) for p in cc.CLOSE_WRITES}
    assert bare == set(pr.CLOSE_RESIDUE) == {*crc.RECORD_FILES, crc.STAMP}
    assert not bare & set(cc.LEDGER) and cc.LEDGER == (red.LEDGER, red.PAGE)
    assert cc.ABSENCE == pr.ABSENCE and cc.STAMP == crc.STAMP == pr.CLOSE_STAMP and cc.HANDOFF == pr.CLOSE_HANDOFF
    for key in ("privacy-absence", "ci-run-record"):
        record = cc.BY_RECORD[key]
        assert {cc._bare(p) for p in (*record.tolerates, *record.files)} - {cc.ABSENCE} <= bare and record.reads == ("**",)
    assert cc.BY_RECORD["privacy-absence"].tolerates == cc.CLOSE_WRITES


def test_the_phases_write_what_the_waiver_chain_declares_and_keep_its_order() -> None:
    steps = wrc.BY_KEY
    for key in ("space-stats", "removal-patch", "post-delete-rehearsal", "runbook-rehearsal", "hf-plan-continuity"):
        phase = next(p for p in cc.ORDER if p.key == key)
        assert phase.writes == steps[key].writes and phase.command == steps[key].command, key
    assert cc.SNAPSHOTS.writes == wrc.SNAPSHOT_FILES == sf.SNAPSHOT_FILES[2:] + sf.SNAPSHOT_FILES[:2]
    assert {cc._bare(w) for w in cc.STAMP_PHASE.writes} == set(steps["paper-stamp"].writes) and cc.STAMP_PHASE.command == steps["paper-stamp"].command
    order = [p.key for p in cc.ORDER]
    place = {"hf-plan": "snapshots", "availability": "snapshots"}
    for step in wrc.STEPS:
        for dep in step.after:
            a, b = place.get(dep, dep), place.get(step.key, step.key)
            if a in order and b in order and a != b:
                assert order.index(a) < order.index(b), (dep, step.key)
    makefile = (_ROOT / "Makefile").read_text()
    for phase in cc.ORDER:
        for target in re.findall(r"make ([a-z0-9-]+)", phase.command):
            assert re.search(rf"^{re.escape(target)}:", makefile, re.M), (phase.key, target)


def test_the_waiver_owner_package_record_reads_the_package_scripts_evidence_and_outputs() -> None:
    record = cc.BY_RECORD["waiver-owner-package"]
    assert record.files == (wodp.RECORD, wodp.RENDERING) == cc.WAIVER_OWNER_PACKAGE
    for rel in wodp.EVIDENCE:
        assert cc.hits(record, rel), rel
    for rel in (
        "scripts/history_waiver_followup.py",
        "scripts/waiver_equality_rule_analysis.py",
        "scripts/waiver_rule_decision.py",
        "scripts/waiver_owner_decision_package.py",
    ):
        assert cc.hits(record, rel), rel
    phase = next(p for p in cc.ORDER if p.key == "waiver-owner-package")
    assert phase.command == "make waiver-owner-d149-d211" and phase.writes == cc.WAIVER_OWNER_PACKAGE


def test_the_plan_reads_every_tracked_file_it_staged_and_every_space_build_input() -> None:
    plan = json.loads((_ROOT / cc.PLAN[0]).read_text())
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=_ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
    by_digest: dict[str, list[str]] = {}
    for rel in tracked:
        path = _ROOT / rel
        if rel and path.is_file() and not path.is_symlink():
            by_digest.setdefault(hashlib.sha256(path.read_bytes()).hexdigest(), []).append(rel)
    record = cc.BY_RECORD["hf-plan"]
    sourced = 0
    for target in ("dataset", "model", "space"):
        for staged, entry in plan["targets"][target]["staged"].items():
            sources = by_digest.get(entry["sha256"], [])
            sourced += bool(sources)
            assert not sources or any(cc.hits(record, rel) for rel in sources), (target, staged, sources)
    assert sourced >= 10, "the committed plan and the tree share too few files for this test to mean anything"
    for rel in hpc.BUILD_INPUTS:
        assert cc.hits(record, rel), rel
    for staged in plan["targets"]["space"]["staged"]:
        source = sf._space_source(_ROOT, staged)
        assert source is None or cc.hits(record, source.relative_to(_ROOT).as_posix()), staged


def test_the_availability_record_reads_every_file_it_compared_and_the_lists_it_keeps() -> None:
    snap = json.loads((_ROOT / cc.AVAILABILITY[0]).read_text())
    record = cc.BY_RECORD["availability"]
    compared = [entry["repo_path"] for repo in ("dataset", "model", "space") for entry in snap["hub"][repo].get("files", {}).values()]
    assert compared and all(cc.hits(record, rel) for rel in compared), compared
    listed = snap["checkout"]["paper_files_changed_since_version_tag"] + snap["checkout"]["metadata_files_changed_since_version_tag"]
    assert all(cc.hits(record, rel) for rel in listed), listed
    # The stamp is already among the names that differ from the tag, so its revision line moves nothing.
    assert cc.STAMP in listed and not cc.hits(record, cc.STAMP_LINE)


def test_the_space_counts_tests_and_entries_so_either_moves_the_two_snapshots() -> None:
    import export_space_data as esd

    counts = esd._repo_counts()
    assert set(counts) == {"n_tests", "n_decisions"}
    record = cc.BY_RECORD["space-stats"]
    assert cc.hits(record, "tests/test_close_chain.py") and cc.hits(record, "docs/DECISIONS.md") and cc.hits(record, "tests/agreement/test_x.py")
    assert cc.hits(cc.BY_RECORD["hf-plan"], cc.STATS) and cc.hits(cc.BY_RECORD["availability"], cc.STATS)


def test_the_removal_patch_reads_the_three_files_and_the_status_block_lies_below_its_hunk() -> None:
    assert cc.REMOVAL_EDITED == tuple(str(p) for p in (hwc.SCAN_PATH, hwc.PRIVACY_DOC, hwc.HANDOFF_DOC))
    assert cc.PATCH == str(hwc.PATCH_PATH)
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed: there is no patch whose line numbers an edit could move")
    patch = (_ROOT / cc.PATCH).read_text()
    assert set(re.findall(r"^diff --git a/(\S+) ", patch, re.M)) == set(cc.REMOVAL_EDITED)
    section = patch.split(f"diff --git a/{cc.HANDOFF} ", 1)[1].split("\ndiff --git ", 1)[0]
    ends = [int(start) + int(length) for start, length in re.findall(r"^@@ -(\d+),(\d+) ", section, re.M)]
    lines = (_ROOT / cc.HANDOFF).read_text().splitlines()
    begin = next(i for i, line in enumerate(lines, 1) if line == pr.CLOSE_STATUS_BEGIN)
    assert ends and begin > max(ends), "the close rewrites the status block; above the removal's hunk it would move the patch's line numbers"


def test_an_edit_above_the_removals_passage_moves_the_patch_and_one_below_does_not(tmp_path: Path) -> None:
    if not secret_scan.HISTORY_WAIVERS:
        pytest.skip("the waiver is removed")
    for rel in cc.REMOVAL_EDITED:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text((_ROOT / rel).read_text())
    was = hwc.build_patch(tmp_path, secret_scan.HISTORY_WAIVERS)
    assert was == (_ROOT / cc.PATCH).read_text()
    handoff = tmp_path / cc.HANDOFF
    text = handoff.read_text()
    handoff.write_text(text.replace(pr.CLOSE_STATUS_END, "one more generated line\n" + pr.CLOSE_STATUS_END))
    assert hwc.build_patch(tmp_path, secret_scan.HISTORY_WAIVERS) == was, "the status block is tolerated because this holds"
    handoff.write_text("one more line of prose at the top\n" + text)
    assert hwc.build_patch(tmp_path, secret_scan.HISTORY_WAIVERS) != was


def test_the_page_is_the_rendering_and_names_every_phase_record_and_control() -> None:
    page = (_ROOT / cc.DOC).read_text()
    assert page == cc.render()
    assert "NOT REFUSED" not in page
    for key in [p.key for p in cc.ORDER] + [r.key for r in cc.RECORDS] + [c.key for c in cc.CONTROLS]:
        assert f"`{key}`" in page, key
    assert cc.main(["check"]) == 0


def test_the_red_ledgers_own_account_no_longer_says_after_the_record_is_final() -> None:
    assert "once its record is final" not in (red.__doc__ or "") and "before the absence record" in (red.__doc__ or "")
    line = next(line for line in (_ROOT / "Makefile").read_text().splitlines() if line.startswith("ci-red-history:"))
    assert "once its run record is final" not in line and "before `make privacy-record-absence`" in line


def test_the_red_ledger_phase_is_the_strict_live_tail_in_the_only_safe_order() -> None:
    """B4: a close that copies the record offline but never re-observes the workflow cannot reach HEAD strictly."""
    phase = next(p for p in cc.ORDER if p.key == "ci-red-ledger")
    commands = [part.strip() for part in phase.command.split("&&")]
    assert commands == ["make ci-red-history-observe", "make ci-red-history", "make check-ci-red-history STRICT=1"]
    assert tuple(phase.writes) == cc.LEDGER
    assert "whole-listing observation" in (phase.what or "")
    assert "before the ledger commit" in (phase.what or "")


# --- the ledger before the absence record ---------------------------------------------------------


def _run(run_id: int, sha: str, conclusion: str | None = "success", status: str = "completed") -> dict[str, object]:
    return {"id": run_id, "head_sha": sha, "status": status, "conclusion": conclusion, "attempt": 1}


def test_the_ledger_is_settled_only_when_every_listed_run_is_finished_and_every_red_one_is_held() -> None:
    a, b = "a" * 40, "b" * 40
    snapshot = {"branches": {"hillclimb/x": {"runs": [_run(2, b, "failure"), _run(1, a)]}}}
    ledger = {"red_runs": [{"run_id": 2}]}
    assert cc.ledger_settled(snapshot, ledger, "hillclimb/x", b) == []
    assert cc.ledger_settled(snapshot, ledger, None, None) == []
    missing = cc.ledger_settled(snapshot, {"red_runs": []}, "hillclimb/x", b)
    assert len(missing) == 1 and "run 2" in missing[0] and "not in the ledger" in missing[0]
    unfinished = {"branches": {"hillclimb/x": {"runs": [_run(3, b, None, "in_progress"), _run(2, a, "failure")]}}}
    assert ["had not finished" in line or "no finished run" in line for line in cc.ledger_settled(unfinished, ledger, "hillclimb/x", b)] == [True, True]
    assert any("does not name `hillclimb/y`" in line for line in cc.ledger_settled(snapshot, ledger, "hillclimb/y", b))
    c = "c" * 40
    assert any(f"no finished run of {c[:12]}" in line for line in cc.ledger_settled(snapshot, ledger, "hillclimb/x", c))
    # The same question the ledger's own strict check asks, where the two overlap.
    full = {"branches": {"hillclimb/x": {"runs": [_run(2, b, "failure"), _run(1, a)]}}}
    assert bool(red.snapshot_errors({"red_runs": []}, full)[1]) == bool(cc.ledger_settled(full, {"red_runs": []}, None, None))


def test_next_phase_is_the_first_in_the_order_that_retakes_a_stale_record() -> None:
    none: dict[str, list[str]] = {key: [] for key in cc.ALL_RECORDS}
    assert cc.next_phase(none) is None
    assert cc.next_phase(none | {"paper-stamp": ["x"], "availability": ["x"]}) is cc.SNAPSHOTS
    assert cc.next_phase(none | {"paper-stamp": ["x"], "ci-run-record": ["x"]}) is cc.STAMP_PHASE
    assert cc.next_phase(none | {"ci-run-record": ["x"]}) is cc.CLOSE_RECORD


# --- executable push admission --------------------------------------------------------------------


def test_push_admission_tables_are_sound_and_distinguish_the_snapshot_head_from_later_pushes() -> None:
    """push-1 has a principled exception because the snapshots cannot name their own commit;
    push-2 and push-3 have no such exception. The candidate admission is stricter than the bare
    path-walk requirement precisely so a stale availability snapshot or owner dossier cannot be
    carried silently onto the head that is supposed to validate green."""
    assert cc.push_gate_table_errors() == []
    assert cc.PUSH_GATE_RECORDS["push-1"] == cc.PRE_PUSH_VALIDATE_HELD
    for key in cc.SNAPSHOT_ORDERED_RECORDS:
        assert key not in cc.PUSH_GATE_RECORDS["push-1"]
        assert key in cc.PUSH_GATE_RECORDS["push-2"]
    assert {"ci-red-ledger", "privacy-absence", "paper-stamp"} <= set(cc.PUSH_GATE_RECORDS["push-2"])
    assert cc.PUSH_GATE_RECORDS["push-3"] == cc.ALL_RECORDS
    for phase in cc.ORDER:
        if phase.push:
            assert set(phase.requires) <= set(cc.PUSH_GATE_RECORDS[phase.key])


def test_push_refusals_name_the_stale_snapshot_or_dossier_and_never_pass_an_unevaluated_record() -> None:
    none: dict[str, list[str]] = {key: [] for key in cc.ALL_RECORDS}
    assert cc.push_refusals(none, "push-2") == []
    stale = none | {"availability": ["docs/AVAILABILITY.json is not of this checkout"]}
    assert cc.push_refusals(stale, "push-1") == []
    refused = cc.push_refusals(stale, "push-2")
    assert len(refused) == 1 and "`push-2` needs `availability`" in refused[0] and "not of this checkout" in refused[0]
    dossier = none | {"owner-decision-dossier": ["the dossier pins older snapshot bytes"]}
    assert any("owner-decision-dossier" in line for line in cc.push_refusals(dossier, "push-2"))
    missing = cc.push_refusals({}, "push-2")
    assert missing and all("was not evaluated" in line for line in missing)
    procedural = [{"check": "close-integration-checklist", "why_not": ["check exits 1"], "retake": "make close-integration-checklist"}]
    procedural_refusal = cc.push_refusals(none, "push-2", procedural)
    assert len(procedural_refusal) == 1
    assert "generated artifact `close-integration-checklist`" in procedural_refusal[0]
    assert "after the red-ledger retake and before the privacy absence record" in procedural_refusal[0]
    with pytest.raises(ValueError, match="unknown push"):
        cc.push_refusals(none, "push-4")


def test_the_machine_readable_push_report_is_admission_evidence_and_writes_nothing(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    standings: dict[str, list[str]] = {key: [] for key in cc.ALL_RECORDS}
    standings["availability"] = ["stale snapshot"]
    monkeypatch.setattr(cc, "standings", lambda _root: standings)
    monkeypatch.setattr(
        cc,
        "procedural_generated_rows",
        lambda _root: [{"check": "close-integration-checklist", "command": "check", "retake": "retake", "stands": "yes", "why_not": []}],
    )
    monkeypatch.setattr(cc, "_git", lambda _root, *args: "branch-name" if args[0] == "symbolic-ref" else "f" * 40)
    report = cc.push_report(_ROOT, "push-2")
    assert report["schema"] == "vernier.close-push-admission/1"
    assert report["admission"] == "refused"
    assert report["branch"] == "branch-name"
    row = next(row for row in report["required_records"] if row["record"] == "availability")
    assert row["stands"] == "no" and row["why_not"] == ["stale snapshot"]
    assert report["procedural_generated_artifacts"][0]["check"] == "close-integration-checklist"
    assert cc.print_push_check(_ROOT, "push-2", as_json=True) == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["push"] == "push-2" and printed["refusals"]


# --- the two gates of a closed head, asked in a scratch repository --------------------------------


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def _commit(root: Path, message: str, files: dict[str, str]) -> str:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture
def closed(tmp_path: Path) -> tuple[Path, str, str]:
    """A scratch history: the head GitHub passed, then the two commits of a close."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    _git(tmp_path, "config", "user.name", "t")
    block = f"{pr.CLOSE_STATUS_BEGIN}\nbehind\n{pr.CLOSE_STATUS_END}\n"
    stamp = "\\newcommand{\\vernierGitRev}{0000000}\n"
    passed = _commit(tmp_path, "the head GitHub passed", {cc.HANDOFF: "prose\n" + block, cc.STAMP: stamp, cc.RUN_RECORD[0]: "{}\n", cc.RUN_RECORD[1]: "old\n", cc.LEDGER[0]: "{}\n", cc.LEDGER[1]: "old\n"})
    _commit(tmp_path, "close: record", {cc.RUN_RECORD[0]: '{"closed": true}\n', cc.RUN_RECORD[1]: "new\n", cc.HANDOFF: "prose\n" + block.replace("behind", "current")})
    head = _commit(tmp_path, "close: stamp", {cc.STAMP: stamp.replace("0000000", "1111111")})
    return tmp_path, passed, head


def test_both_gates_accept_what_a_close_writes(closed: tuple[Path, str, str]) -> None:
    root, passed, head = closed
    assert crc.tree_delta_reasons(root, passed, head) == []
    for commit in _git(root, "rev-list", f"{passed}..{head}").splitlines():
        assert pr._residue_commit_reasons(root, _git(root, "rev-parse", f"{commit}~1"), commit) == []


def test_a_ledger_commit_after_the_close_is_refused_by_both_gates_of_a_closed_head(closed: tuple[Path, str, str]) -> None:
    """The circle: STRICT=1 wants the red run in the ledger, and neither closed-head gate lets
    the ledger change after the head GitHub passed. So the ledger is settled before."""
    root, passed, head = closed
    late = _commit(root, "ci-red-history after the close", {cc.LEDGER[0]: '{"red_runs": [1]}\n', cc.LEDGER[1]: "new\n"})
    reasons = crc.tree_delta_reasons(root, passed, late)
    assert sorted(reasons) == sorted(f"`{p}` changed after the recorded head" for p in cc.LEDGER)
    residue = pr._residue_commit_reasons(root, head, late)
    assert len(residue) == 1 and "2 path(s) that no close writes" in residue[0] and cc.LEDGER[0] in residue[0]


def test_handoff_prose_in_a_close_commit_is_refused_by_both_gates(closed: tuple[Path, str, str]) -> None:
    root, passed, head = closed
    late = _commit(root, "prose", {cc.HANDOFF: "prose, edited\n" + (root / cc.HANDOFF).read_text().split("\n", 1)[1]})
    assert any("outside its ci-runs-status block" in r for r in crc.tree_delta_reasons(root, passed, late))
    assert any("outside its ci-runs-status block" in r for r in pr._residue_commit_reasons(root, head, late))
