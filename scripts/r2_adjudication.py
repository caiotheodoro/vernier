"""Decision infrastructure for the two open second-rater conflicts, C1 and C2, and for the
consensus (adjudication) stage they meet in. `docs/R2-ADJUDICATION.md` is the owner's reading;
`docs/R2-CONFLICTS.md` and `scripts/r2_conflicts.py` are what this builds on. It decides neither
conflict and writes no label.

    python3 scripts/r2_adjudication.py design [--check]
    python3 scripts/r2_adjudication.py packet --r1 <id> --r2 <id> --manifest V2-ADJUDICATE-153 --out <dir> [--c1 C1-B] [--c2 C2-B]
    python3 scripts/r2_adjudication.py verify-chain --dir <dir> [--out <file>]
    python3 scripts/r2_adjudication.py dry-run [--check]

**design** writes `docs/R2-ADJUDICATION-DESIGN.json`: the conflict taxonomy (every check the
stage tooling runs, the kind of conflict its failure is, and what each option says happens
then), and a design analysis of the registered gate R2-G1 at the registered sample: how many
disagreeing frames the bar of `docs/PREREG-V2.md` tolerates, how sharply the gate separates
agreement levels under stated disagreement models, and what that implies for the number of
frames the consensus pass would hold. The analysis is arithmetic on hypothetical second raters.
It reads the first rater's committed labels only as category counts, uses no judge output, and
is not an estimate of anything: no second-rater label exists.

**packet** is taken before the consensus pass. It issues the stage packet of
`scripts/r2_conflicts.py` for the id `adjudication` and adds what that packet does not hold:
the adjudication manifest is the bytes `scripts/inter_rater_v2.py` writes and has its lock line,
both raters have a record on every frame of the registered manifest, the digests of both
raters' pass files as they were when the disagreeing frames were identified, and the options the
owner says are in force. It writes a skeleton of what the decision entry has to state.

**verify-chain** reads a stage directory (packet, and when present the adjudication packet and
the import report) against the checkout as it is now, re-runs the import check, and says which
state the stage is in under the taxonomy: `stands`, `unfinished`, `reversed` or `void`.

**dry-run** executes the owner's order of work for C1-B and C2-B, and each way it can be
reversed, in a scratch directory with a stub typing fixed placeholder answers under made-up
rater ids, and writes `docs/R2-ADJUDICATION-DRYRUN.json`. The first rater's labels are never
read by it and nothing it writes is a label.

**What this never does.** It writes nothing under `data/labels/` or `data/membership/`, no lock
line and no decision entry. It imports nothing from `vernier.judges` and opens no judge output.
It compares no answer with another answer: which frames two raters disagree on is
`scripts/inter_rater_v2.py`'s to say, and is not recomputed here.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import random
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from math import comb
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import human_labels_cli as cli_mod  # noqa: E402
import r2_conflicts as conflicts  # noqa: E402

from vernier.labels.audit import AUDIT_LOG_NAME, AuditLogError  # noqa: E402

DESIGN_SCHEMA = "vernier.r2_adjudication_design/1"
ADJ_PACKET_SCHEMA = "vernier.r2_adjudication_packet/1"
CHAIN_SCHEMA = "vernier.r2_stage_chain/1"
DRYRUN_SCHEMA = "vernier.r2_adjudication_dryrun/1"
DESIGN_PATH = "docs/R2-ADJUDICATION-DESIGN.json"
DRYRUN_PATH = "docs/R2-ADJUDICATION-DRYRUN.json"
ADJ_PACKET_NAME = "adjudication-packet.json"
ENTRY_NAME = "ENTRY-SKELETON.md"
IMPORT_NAME = "import.json"
FROZEN_LOCK = "docs/FROZEN.sha256"

R1_STORE = "caio"
# docs/PREREG-V2.md, "R2-G1": AC1 at or above 0.70 on ternary hand count and on manipulation.
BAR = Fraction(7, 10)
GATE_TASKS: tuple[str, ...] = ("ternary_hand_count", "active_manipulation")

Check = dict[str, Any]

# --- taxonomy ------------------------------------------------------------------------------------
#
# Every check a stage is held to, and the kind of conflict its failure is. `integrity` kinds
# reverse an option that rests on the check; `progress` kinds leave the stage unfinished and
# reverse nothing; `void` kinds mean the packet no longer describes the stage at all; a
# `structural` kind is the conflict itself, expected, and is answered by the owner's choice.

KINDS: dict[str, dict[str, str]] = {
    "K-SEALED-APPEND": {
        "class": "structural",
        "conflict": "C1",
        "what": "the stage appends to a pass file a lock names; the freeze gate fails from the first label",
    },
    "K-STRICT-ORDER": {
        "class": "structural",
        "conflict": "C2",
        "what": "the strict audit holds the consensus store to a registered manifest's order and cannot exit zero",
    },
    "K-PACKET-VOID": {"class": "void", "conflict": "C1,C2", "what": "the packet was edited, or the stage it names is no longer one the registration has"},
    "K-INPUT-DRIFT": {"class": "void", "conflict": "C1,C2", "what": "the rubric, the registration, the manifest or the labelling path is not the bytes the packet saw"},
    "K-REWRITE": {"class": "integrity", "conflict": "C1", "what": "a record the packet saw was changed, removed or reordered, or another pass file changed"},
    "K-BAD-RECORD": {"class": "integrity", "conflict": "C1,C2", "what": "an added record is on the wrong rater, pass, manifest or rubric revision, repeats a frame, runs backwards in time, or breaks rubric rule 12"},
    "K-ORDER": {"class": "integrity", "conflict": "C2", "what": "the labels are not the first labels of the order seeded for the packet's own manifest"},
    "K-LOG-BROKEN": {"class": "integrity", "conflict": "C1,C2", "what": "the audit log's hash chain does not verify or no longer begins with what the packet saw"},
    "K-UNATTESTED": {"class": "integrity", "conflict": "C1,C2", "what": "an added record has no single label_recorded event from the labelling CLI: it reached the file another way"},
    "K-WRONG-SESSION": {"class": "integrity", "conflict": "C1,C2", "what": "a session since the packet ran another stage, other manifest bytes, another CLI, or used the store-drift waiver"},
    "K-UNPARSEABLE": {"class": "integrity", "conflict": "C1,C2", "what": "the pass file is not an array of label records"},
    "K-INCOMPLETE": {"class": "progress", "conflict": "C1,C2", "what": "not every frame of the manifest is labelled"},
    "K-MANIFEST-FORM": {"class": "void", "conflict": "C2", "what": "the adjudication manifest is not the bytes the analysis writes: unsorted, repeated, reformatted or empty"},
    "K-MANIFEST-UNSEALED": {"class": "progress", "conflict": "C2", "what": "the adjudication manifest has no line in the lock, or the line is for other bytes"},
    "K-RATERS-INCOMPLETE": {"class": "void", "conflict": "C2", "what": "a rater has no record on some frame of the registered manifest, so the disagreeing frames are not identified"},
    "K-LATE-PACKET": {"class": "integrity", "conflict": "C2", "what": "the consensus store already held a label on this manifest when the packet was taken"},
    "K-RATERS-MOVED": {"class": "integrity", "conflict": "C2", "what": "a rater's pass file is not the bytes it was when the adjudication packet was taken, so the manifest may no longer be the disagreeing frames"},
    "K-REPORT-STALE": {"class": "integrity", "conflict": "C1,C2", "what": "the import report on disk is not what the import check says of the store now"},
    "K-LOCK-ELSEWHERE": {"class": "integrity", "conflict": "C1", "what": "a lock names the pass file with a digest that is neither the one sealed at the packet nor the file now, or a lock that named it at the packet no longer does"},
    "K-PACKET-REPLACED": {"class": "void", "conflict": "C1,C2", "what": "a packet in the directory is not the one whose digest the owner's entry holds, or is gone: a packet carries its own digest, which detects an edit and not a replacement"},
    "K-REPORT-REPLACED": {"class": "integrity", "conflict": "C1,C2", "what": "the import report in the directory is not the one whose digest the owner's entry holds, or is gone"},
    "K-NOT-CHECKED": {"class": "progress", "conflict": "C1,C2", "what": "a check a declared option rests on was not run: the adjudication packet or the complete import report it needs is not in the directory"},
}

# Check name -> kind. The first block is `scripts/r2_conflicts.py import-check`'s; the test holds
# it to every name that function can emit. The second is this script's.
CHECK_KIND: dict[str, str] = {
    "packet_intact": "K-PACKET-VOID",
    "stage_still_valid": "K-PACKET-VOID",
    "inputs_unchanged": "K-INPUT-DRIFT",
    "grew_only": "K-REWRITE",
    "store_parses": "K-UNPARSEABLE",
    "added_records": "K-BAD-RECORD",
    "seeded_order": "K-ORDER",
    "log_extends_packet": "K-LOG-BROKEN",
    "added_records_attested": "K-UNATTESTED",
    "sessions_on_packet_stage": "K-WRONG-SESSION",
    "complete": "K-INCOMPLETE",
    "stage_valid": "K-PACKET-VOID",
    "manifest_as_written": "K-MANIFEST-FORM",
    "manifest_sealed": "K-MANIFEST-UNSEALED",
    "raters_complete_on_parent": "K-RATERS-INCOMPLETE",
    "issued_before_first_label": "K-LATE-PACKET",
    "adjudication_packet_intact": "K-PACKET-VOID",
    "stage_packet_is_the_one_named": "K-PACKET-VOID",
    "raters_as_identified": "K-RATERS-MOVED",
    "report_reproduces": "K-REPORT-STALE",
    "lock_line_is_a_known_digest": "K-LOCK-ELSEWHERE",
    "stage_packet_is_the_one_pinned": "K-PACKET-REPLACED",
    "adjudication_packet_is_the_one_pinned": "K-PACKET-REPLACED",
    "import_report_is_the_one_pinned": "K-REPORT-REPLACED",
    "declared_option_checks_ran": "K-NOT-CHECKED",
}

STAGES: list[dict[str, Any]] = [
    {"id": "S1", "rater": "R2", "pass": "primary", "manifest": "V2-R2-153", "C1": "reached only if the file is sealed before S3", "C2": "no"},
    {"id": "S2", "rater": "adjudication", "pass": "primary", "manifest": "V2-ADJUDICATE-153", "C1": "no: first stage of this store", "C2": "yes"},
    {"id": "S3", "rater": "R2", "pass": "primary", "manifest": "V2-EXTRA-117", "C1": "yes if S1's file was sealed (not under C1-A)", "C2": "no"},
    {"id": "S4", "rater": "R1", "pass": "primary", "manifest": "V2-EXTRA-117", "C1": "yes: the file has been sealed since before the second registration", "C2": "no"},
    {"id": "S5", "rater": "adjudication", "pass": "primary", "manifest": "V2-ADJUDICATE-117", "C1": "yes if S2's file was sealed", "C2": "yes"},
    {"id": "S6", "rater": "R1 or R2", "pass": "retest", "manifest": "V2-R2-153", "C1": "no: a retest has its own file", "C2": "no"},
]

_INTEGRITY = sorted(k for k, v in KINDS.items() if v["class"] == "integrity")
_C1_INTEGRITY = [k for k in _INTEGRITY if "C1" in KINDS[k]["conflict"]]
_C2_INTEGRITY = [k for k in _INTEGRITY if "C2" in KINDS[k]["conflict"]]

OPTIONS: dict[str, dict[str, Any]] = {
    "C1-A": {
        "conflict": "C1",
        "summary": "seal a rater's pass file only after that rater's last stage",
        "available_for": ["R2", "adjudication"],
        "implemented": "yes: no code path; the import report written with OUT records the intermediate digest",
        "departs_from_registration": "no",
        "rests_on": ["grew_only", "added_records_attested", "sessions_on_packet_stage"],
        "exit_condition": "make r2-import-check PACKET=<dir>/packet.json COMPLETE=1 OUT=<dir>/import.json after each stage; check_frozen.py --write after the last",
        "reversed_by": _C1_INTEGRITY,
        "consequence": "the stage's labels are reported as unattested, with the report; nothing was sealed, so no lock line changes",
        "consequence_source": "docs/R2-CONFLICTS.md for C1-B, carried over here; the owner's entry has to adopt it",
        "also_reversed_by": "sealing the file between the rater's stages: the next stage is then C1-B's",
    },
    "C1-B": {
        "conflict": "C1",
        "summary": "re-seal a file that only grew, as a dated entry holding the earlier digest",
        "available_for": ["R1", "R2", "adjudication"],
        "implemented": "yes: the checks; the lock line is replaced by the owner by hand",
        "departs_from_registration": "no; it replaces a lock line, which is a deviation of AGENTS.md rule 1 recorded by the entry",
        "rests_on": ["grew_only", "added_records_attested", "sessions_on_packet_stage", "lock_line_is_a_known_digest"],
        "exit_condition": "make r2-import-check PACKET=<dir>/packet.json COMPLETE=1 OUT=<dir>/import.json, then make r2-stage-chain DIR=<dir> before and after the lock line is replaced",
        "reversed_by": _C1_INTEGRITY,
        "consequence": "the stage's labels are reported as unattested, with the report, and the sealed digest stays the one in the lock",
        "consequence_source": "docs/R2-CONFLICTS.md, 'What would reverse it'",
        "also_reversed_by": "nothing else on record",
    },
    "C1-C": {
        "conflict": "C1",
        "summary": "a separate pass file or rater id for the extension",
        "available_for": [],
        "implemented": "no",
        "departs_from_registration": "yes: docs/PREREG-V2.md fixes the tool and both commands",
        "rests_on": [],
        "exit_condition": "none",
        "reversed_by": [],
        "consequence": "not applicable",
        "consequence_source": "docs/R2-CONFLICTS.md lists it so that it is ruled out in writing",
        "also_reversed_by": "not applicable",
    },
    "C2-A": {
        "conflict": "C2",
        "summary": "leave the auditor; run it without --strict and record presentation_order as the one check not passing",
        "available_for": ["adjudication"],
        "implemented": "yes: the runbook as it stands",
        "departs_from_registration": "no",
        "rests_on": [],
        "exit_condition": "python3 scripts/r2_audit.py --rater adjudication, every check but presentation_order passing",
        "reversed_by": [],
        "consequence": "nothing checks the order the consensus frames were shown in, so no order failure can reverse it; make r2-audit-export cannot write the stage's export",
        "consequence_source": "docs/R2-CONFLICTS.md",
        "also_reversed_by": "choosing C2-B or C2-C",
    },
    "C2-B": {
        "conflict": "C2",
        "summary": "leave the auditor; make the complete import check the consensus stage's exit condition beside the non-strict audit",
        "available_for": ["adjudication"],
        "implemented": "yes",
        "departs_from_registration": "no",
        "rests_on": ["seeded_order", "added_records_attested", "sessions_on_packet_stage", "complete", "raters_as_identified", "manifest_sealed"],
        "exit_condition": "make r2-import-check PACKET=<dir>/packet.json COMPLETE=1 OUT=<dir>/import.json, then make r2-stage-chain DIR=<dir>",
        "reversed_by": _C2_INTEGRITY,
        "consequence": "the consensus stage's exit condition is not met and the entry says so with the report; whether the consensus labels are then used, or every quantity on consensus gold is reported as not evaluated, is the owner's to state in that entry and is not decided by this tooling",
        "consequence_source": "proposed here for the owner's entry; docs/R2-CONFLICTS.md gives only 'choosing C2-C' as what reverses C2-B",
        "also_reversed_by": "choosing C2-C: the strict audit is the exit condition again and this check is redundant for the consensus stage",
    },
    "C2-C": {
        "conflict": "C2",
        "summary": "change scripts/r2_audit.py so the consensus id is held to its own manifest's order",
        "available_for": ["adjudication"],
        "implemented": "no",
        "departs_from_registration": "no; it changes what --strict means for one id, so make r2-rehearsal has to be retaken and the runbook's section rewritten in the same change",
        "rests_on": [],
        "exit_condition": "make r2-audit RATER=adjudication, once the auditor is changed",
        "reversed_by": [],
        "consequence": "not implemented; no reversal is defined until it is",
        "consequence_source": "docs/R2-CONFLICTS.md",
        "also_reversed_by": "not applicable",
    },
}

STATES: dict[str, str] = {
    "stands": "no check fails; what the declared options rest on holds for this stage as the checkout is now",
    "unfinished": "only progress checks fail; nothing is reversed and nothing is finished",
    "reversed": "an integrity check fails; each declared option that lists its kind under reversed_by is reversed, with the consequence the option states",
    "void": "the packet no longer describes the stage; nothing can be said from it, and the stage's labels are not attested by this packet",
}


def taxonomy() -> dict[str, Any]:
    return {
        "conflicts": {
            "C1": {"status": "open", "statement": "a pass file sealed at the end of one stage is the file the next stage appends to", "options": ["C1-A", "C1-B", "C1-C"]},
            "C2": {"status": "open", "statement": "the strict audit cannot pass the consensus store", "options": ["C2-A", "C2-B", "C2-C"]},
            "C3": {"status": "closed by D144", "statement": "run before the second rater had finished, the analysis already named the disagreeing frames", "options": []},
        },
        "kinds": KINDS,
        "check_kind": CHECK_KIND,
        "options": OPTIONS,
        "stages": STAGES,
        "states": STATES,
        "precedence": ["void", "reversed", "unfinished", "stands"],
    }


def stage_state(failed: list[str], declared: list[str]) -> dict[str, Any]:
    """The state of a stage given the names of the checks that fail and the options in force."""
    unknown = sorted(set(failed) - set(CHECK_KIND))
    if unknown:
        raise ValueError(f"check(s) the taxonomy does not classify: {unknown}")
    kinds = sorted({CHECK_KIND[name] for name in failed})
    classes = {KINDS[k]["class"] for k in kinds}
    state = next((s for s, c in (("void", "void"), ("reversed", "integrity"), ("unfinished", "progress")) if c in classes), "stands")
    reversed_options = [o for o in declared if state == "reversed" and set(kinds) & set(OPTIONS[o]["reversed_by"])] if state == "reversed" else []
    return {
        "state": state,
        "reading": STATES[state],
        "failed_checks": sorted(failed),
        "kinds": kinds,
        "declared_options": declared,
        "options_reversed": reversed_options,
        "consequences": {o: OPTIONS[o]["consequence"] for o in reversed_options},
        "integrity_failures_no_declared_option_rests_on": sorted(
            k for k in kinds if KINDS[k]["class"] == "integrity" and not any(k in OPTIONS[o]["reversed_by"] for o in declared)
        )
        if state == "reversed"
        else [],
    }


# --- R2-G1 at the registered sample: tolerance and separation --------------------------------------


def ac1(pairs_agree: int, n: int, pooled_twice: list[int]) -> Fraction:
    """Gwet's AC1 as `vernier.agreement.core._gwet_ac1_from_pairs` computes it, in exact
    arithmetic. `pooled_twice[c]` is rater A's count of category c plus rater B's."""
    q = len(pooled_twice)
    p_a = Fraction(pairs_agree, n)
    p_e = sum((Fraction(c, 2 * n) * (1 - Fraction(c, 2 * n)) for c in pooled_twice), Fraction(0)) / (q - 1)
    return Fraction(1) if p_e >= 1 else (p_a - p_e) / (1 - p_e)


def _f(value: Fraction, places: int = 4) -> float:
    return float(round(value, places))


def r1_counts(root: Path) -> dict[str, list[int]]:
    """Category counts of the first rater's primary labels on `V2-R2-153`. Counts only."""
    on = {frame.frame_id for frame in cli_mod._load_frame_manifest(conflicts.manifest_path(root, "V2-R2-153"))}
    records = [r for r in conflicts._raw_records(root / "data" / "labels" / R1_STORE / "primary.json") if r.get("frame_id") in on]
    hands = [sum(1 for r in records if r["hands_visible"] == c) for c in (0, 1, 2)]
    manip = [sum(1 for r in records if r["manipulation"] is value) for value in (False, True)]
    if sum(hands) != len(on) or sum(manip) != len(on):
        raise ValueError("the first rater's primary pass does not cover V2-R2-153 with valid answers")
    return {"ternary_hand_count": hands, "active_manipulation": manip}


def binary_tolerance(counts: list[int]) -> dict[str, Any]:
    """Whatever the second rater answers: the most disagreeing frames at which the bar is met by
    every answer vector, and the most at which it is met by any. Exact, by enumeration of how
    many of the first rater's `no` frames and `yes` frames differ."""
    n0, n1 = counts
    n = n0 + n1
    lo: dict[int, Fraction] = {}
    hi: dict[int, Fraction] = {}
    for d0 in range(n0 + 1):
        for d1 in range(n1 + 1):
            d = d0 + d1
            value = ac1(n - d, n, [2 * n0 - d0 + d1, 2 * n1 - d1 + d0])
            lo[d] = min(lo.get(d, value), value)
            hi[d] = max(hi.get(d, value), value)
    return _tolerance(n, lo, hi, "exact over every answer vector")


def ternary_tolerance(counts: list[int]) -> dict[str, Any]:
    """The same for three categories, as outer bounds: for d disagreeing frames, AC1 is bounded
    over every second-rater category count that d changed frames can reach. Some such counts
    are not reachable with exactly d (only with fewer), so the bounds are valid and not tight."""
    n = sum(counts)
    pe_by_moved: dict[int, tuple[Fraction, Fraction]] = {}
    for m0 in range(n + 1):
        for m1 in range(n + 1 - m0):
            second = [m0, m1, n - m0 - m1]
            moved = sum(max(0, a - b) for a, b in zip(counts, second, strict=True))
            pooled = [Fraction(a + b, 2 * n) for a, b in zip(counts, second, strict=True)]
            p_e = sum((p * (1 - p) for p in pooled), Fraction(0)) / 2
            best = pe_by_moved.get(moved)
            pe_by_moved[moved] = (p_e, p_e) if best is None else (min(best[0], p_e), max(best[1], p_e))
    lo: dict[int, Fraction] = {}
    hi: dict[int, Fraction] = {}
    pe_min, pe_max = Fraction(1), Fraction(0)
    for d in range(n + 1):
        if d in pe_by_moved:
            pe_min, pe_max = min(pe_min, pe_by_moved[d][0]), max(pe_max, pe_by_moved[d][1])
        p_a = Fraction(n - d, n)
        lo[d], hi[d] = (p_a - pe_max) / (1 - pe_max), (p_a - pe_min) / (1 - pe_min)
    return _tolerance(n, lo, hi, "outer bounds over every category count reachable with at most that many changed frames")


def _tolerance(n: int, lo: dict[int, Fraction], hi: dict[int, Fraction], method: str) -> dict[str, Any]:
    certain = max(d for d in range(n + 1) if all(lo[e] >= BAR for e in range(d + 1)))
    possible = max(d for d in range(n + 1) if hi[d] >= BAR)
    return {
        "method": method,
        "n": n,
        "bar_met_by_every_answer_vector_up_to_disagreeing_frames": certain,
        "bar_met_by_no_answer_vector_from_disagreeing_frames": possible + 1,
        "raw_agreement_at_those": [_f(Fraction(n - certain, n)), _f(Fraction(n - possible - 1, n))],
        "ac1_range_at_those": [[_f(lo[certain]), _f(hi[certain])], [_f(lo[possible + 1]), _f(hi[possible + 1])]],
    }


BINARY_MODELS: dict[str, str] = {
    "symmetric": "each frame differs with the same probability, whatever the first rater answered",
    "only_first_rater_yes_differs": "only frames the first rater answered yes differ, at the rate that gives the same expected number of differing frames",
    "only_first_rater_no_differs": "only frames the first rater answered no differ, at that rate",
}
TERNARY_MODELS: dict[str, str] = {
    "uniform": "a differing frame takes either other hand count with equal probability",
    "adjacent": "a differing frame moves one hand count up or down (from one hand, either way with equal probability)",
}
RATES_PERCENT: tuple[int, ...] = tuple(range(0, 42, 2))
SIMULATIONS = 4000
SEED = 777


def _binomial_weights(n: int, num: int, den: int) -> list[int]:
    """Numerators of Binomial(n, num/den) probabilities over den**n. Integers only."""
    return [comb(n, k) * num**k * (den - num) ** (n - k) for k in range(n + 1)]


def binary_curve(counts: list[int], model: str) -> list[dict[str, Any]]:
    """P(AC1 >= bar) by the expected share of differing frames, exact: integer arithmetic over
    the joint binomial of how many `no` frames and how many `yes` frames differ."""
    n0, n1 = counts
    n = n0 + n1
    meets = [[ac1(n - d0 - d1, n, [2 * n0 - d0 + d1, 2 * n1 - d1 + d0]) >= BAR for d1 in range(n1 + 1)] for d0 in range(n0 + 1)]
    rows: list[dict[str, Any]] = []
    for percent in RATES_PERCENT:
        # per-frame probabilities as integers over a common denominator
        if model == "symmetric":
            (p0, q0), (p1, q1) = (percent, 100), (percent, 100)
        elif model == "only_first_rater_yes_differs":
            (p0, q0), (p1, q1) = (0, 1), (percent * n, 100 * n1)
        else:
            (p0, q0), (p1, q1) = (percent * n, 100 * n0), (0, 1)
        if p0 > q0 or p1 > q1:
            rows.append({"expected_share_differing_percent": percent, "p_bar_met": None, "why_absent": "the rate exceeds one on the frames that can differ"})
            continue
        w0, w1 = _binomial_weights(n0, p0, q0), _binomial_weights(n1, p1, q1)
        mass = sum(w0[d0] * sum(w1[d1] for d1 in range(n1 + 1) if meets[d0][d1]) for d0 in range(n0 + 1))
        rows.append({"expected_share_differing_percent": percent, "p_bar_met": _f(Fraction(mass, q0**n0 * q1**n1), 6)})
    return rows


def ternary_curve(counts: list[int], model: str) -> list[dict[str, Any]]:
    """The same for the ternary hand count by simulation: `random.Random` uniforms compared
    with a rate, integer counts, AC1 and the comparison with the bar in exact arithmetic, so the
    counts reported do not depend on the machine's floating point library."""
    n = sum(counts)
    rows: list[dict[str, Any]] = []
    for percent in RATES_PERCENT:
        rng = random.Random(f"{SEED}:{model}:{percent}")
        rate = percent / 100
        met = 0
        values: list[Fraction] = []
        for _ in range(SIMULATIONS):
            second = [0, 0, 0]
            differing = 0
            for category, count in enumerate(counts):
                others = [c for c in range(3) if c != category]
                for _frame in range(count):
                    u = rng.random()
                    if u >= rate:
                        second[category] += 1
                        continue
                    differing += 1
                    if model == "adjacent" and category != 1:
                        second[1] += 1
                    else:
                        second[others[0] if u < rate / 2 else others[1]] += 1
            value = ac1(n - differing, n, [a + b for a, b in zip(counts, second, strict=True)])
            values.append(value)
            met += value >= BAR
        values.sort()
        rows.append(
            {
                "expected_share_differing_percent": percent,
                "simulations": SIMULATIONS,
                "simulations_bar_met": met,
                "p_bar_met": _f(Fraction(met, SIMULATIONS)),
                "ac1_5th_50th_95th": [_f(values[int(SIMULATIONS * q) - (q == 1)]) for q in (Fraction(1, 20), Fraction(1, 2), Fraction(19, 20))],
            }
        )
    return rows


def _band(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Where on the grid the gate's outcome is nearly certain, and the band between."""
    usable = [r for r in rows if r["p_bar_met"] is not None]
    high = [r["expected_share_differing_percent"] for r in usable if r["p_bar_met"] >= 0.95]
    low = [r["expected_share_differing_percent"] for r in usable if r["p_bar_met"] <= 0.05]
    return {
        "largest_grid_share_with_p_bar_met_at_least_0.95": max(high) if high else None,
        "smallest_grid_share_with_p_bar_met_at_most_0.05": min(low) if low else None,
    }


def workload(n: int, rows_by_task: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Frames the consensus pass would hold: a frame goes to it when it differs on either gate
    task. With share a differing on one task and b on the other, the expected count lies
    between n*max(a,b) (every frame differing on one differs on the other) and n*min(1,a+b)
    (no frame differs on both), whatever links the two tasks."""
    def at_band(task: str) -> int | None:
        share = _band(rows_by_task[task])["largest_grid_share_with_p_bar_met_at_least_0.95"]
        return int(share) if share is not None else None

    shares = {task: at_band(task) for task in GATE_TASKS}
    out: dict[str, Any] = {"n": n, "at_the_largest_grid_shares_where_each_task_meets_the_bar_with_probability_0.95": shares}
    if all(v is not None for v in shares.values()):
        a, b = (Fraction(int(v), 100) for v in shares.values() if v is not None)
        out["expected_frames_to_adjudicate_between"] = [_f(n * max(a, b), 1), _f(n * min(Fraction(1), a + b), 1)]
    out["by_equal_share_on_both_tasks"] = [
        {"share_percent": s, "expected_frames_between": [_f(Fraction(n * s, 100), 1), _f(Fraction(n * min(100, 2 * s), 100), 1)]} for s in (5, 10, 15, 20, 25, 30)
    ]
    return out


def gate_design(root: Path) -> dict[str, Any]:
    counts = r1_counts(root)
    n = sum(counts["active_manipulation"])
    curves: dict[str, dict[str, list[dict[str, Any]]]] = {
        "active_manipulation": {model: binary_curve(counts["active_manipulation"], model) for model in BINARY_MODELS},
        "ternary_hand_count": {model: ternary_curve(counts["ternary_hand_count"], model) for model in TERNARY_MODELS},
    }
    first = {"active_manipulation": "symmetric", "ternary_hand_count": "uniform"}
    return {
        "status": "design_arithmetic_on_hypothetical_second_raters",
        "not": "an estimate, a prediction or a result: no second-rater label exists, and docs/PREREG-V2.md registers no directional prediction",
        "bar": "AC1 >= 0.70 on the point estimate, on ternary hand count and on manipulation, over all frames of V2-R2-153 (docs/PREREG-V2.md, R2-G1)",
        "reads": f"category counts of data/labels/{R1_STORE}/primary.json on V2-R2-153, held fixed as the registration holds them; no judge output; no frame-level record is written",
        "first_rater_category_counts": {"hands_0_1_2": counts["ternary_hand_count"], "active_no_yes": counts["active_manipulation"]},
        "tolerance": {"active_manipulation": binary_tolerance(counts["active_manipulation"]), "ternary_hand_count": ternary_tolerance(counts["ternary_hand_count"])},
        "models": {"active_manipulation": BINARY_MODELS, "ternary_hand_count": TERNARY_MODELS},
        "seed": SEED,
        "curves": curves,
        "separation": {task: {model: _band(rows) for model, rows in by_model.items()} for task, by_model in curves.items()},
        "both_tasks": "the gate needs both; with p and r the two tasks' probabilities, P(both) lies between max(0, p + r - 1) and min(p, r), whatever links the tasks. No joint model is assumed here",
        "consensus_workload": workload(n, {task: curves[task][first[task]] for task in GATE_TASKS}),
        "computed_elsewhere": "docs/R2-POWER-DESIGN.json (scripts/r2_power.py): the registered bootstrap interval on hypothetical tables at the bar, the exact hand-count tolerance, and the probability of R2-G2's verdict on a grid of hypothetical rates",
        "not_computed": [
            "any model of why two raters differ: frame difficulty, a rubric rule read two ways, rule 12 linking the two answers",
            "M-V2's interval width at 120 gold frames per arm",
            "here, tight ternary bounds: the hand-count tolerance in this record is an outer bound; docs/R2-POWER-DESIGN.json holds the exact one",
        ],
    }


def design(root: Path) -> dict[str, Any]:
    return {"schema": DESIGN_SCHEMA, "written_by": "scripts/r2_adjudication.py design", "decides": "nothing", "taxonomy": taxonomy(), "r2_g1_design": gate_design(root)}


# --- the adjudication packet ---------------------------------------------------------------------


def _check(name: str, problems: list[str], detail: str = "") -> Check:
    return {"check": name, "status": "fail" if problems else "pass", "detail": detail, "problems": problems[:10]}


def _lock_digest(root: Path, name: str, lock: str = FROZEN_LOCK) -> str | None:
    path = root / lock
    if not path.is_file():
        return None
    for line in path.read_text().splitlines():
        if not line.startswith("#") and "  " in line and line.split("  ", 1)[1] == name:
            return line.split("  ", 1)[0]
    return None


def _frame_ids(root: Path, rater: str) -> set[str]:
    return {str(r.get("frame_id")) for r in conflicts._raw_records(root / "data" / "labels" / rater / "primary.json")}


def _rater_file(root: Path, rater: str) -> dict[str, Any]:
    name = f"data/labels/{rater}/primary.json"
    return {"file": name, "sha256": conflicts._file_sha(root / name), "records": len(_frame_ids(root, rater)), "lock_sha256": _lock_digest(root, name)}


def adjudication_checks(root: Path, r1: str, r2: str, stem: str) -> list[Check]:
    """What has to hold before the consensus pass on `stem` begins. Frame identity and file
    bytes only: no answer is read."""
    checks = [_check("stage_valid", conflicts.stage_problems(root, conflicts.ADJUDICATION_RATER, "primary", stem), "an adjudication manifest of a registered one, under the consensus id")]
    if checks[0]["problems"]:
        return checks
    parent = conflicts.parent_manifest(stem)
    assert parent is not None
    path = conflicts.manifest_path(root, stem)
    payload = path.read_bytes()
    records = json.loads(payload)
    ids = [r["frame_id"] for r in records]
    form: list[str] = []
    if not ids:
        form.append("the manifest is empty; the analysis writes none when no frame disagrees")
    if ids != sorted(set(ids)):
        form.append("the frames are not in frame-id order without repeats")
    if payload != (json.dumps(records, indent=2) + "\n").encode():
        form.append("the bytes are not the serialisation scripts/inter_rater_v2.py writes")
    checks.append(_check("manifest_as_written", form, "sorted by frame id, no repeat, the analysis script's serialisation"))
    name = f"data/membership/{stem}.json"
    sealed = _lock_digest(root, name)
    checks.append(
        _check(
            "manifest_sealed",
            [] if sealed == conflicts._sha(payload) else [f"{name} has no line in {FROZEN_LOCK}" if sealed is None else f"the line for {name} in {FROZEN_LOCK} is for other bytes"],
            "the manifest has its lock line before the first consensus label (check_frozen.py --write)",
        )
    )
    raters: list[str] = []
    if r1 == r2 or conflicts.ADJUDICATION_RATER in (r1, r2):
        raters.append("the two raters are two ids, neither the consensus id")
    else:
        on_parent = {frame.frame_id for frame in cli_mod._load_frame_manifest(conflicts.manifest_path(root, parent))}
        for rater in (r1, r2):
            try:
                cli_mod._validate_rater_id(rater)
                missing = len(on_parent - _frame_ids(root, rater))
            except ValueError as exc:
                raters.append(str(exc).splitlines()[0])
                continue
            if missing:
                raters.append(f"{rater} has no primary record on {missing} of {len(on_parent)} frames of {parent}")
    checks.append(_check("raters_complete_on_parent", raters, f"both raters have a primary record on every frame of {parent}; the registration identifies disagreeing frames only then"))
    already = len(set(ids) & _frame_ids(root, conflicts.ADJUDICATION_RATER))
    checks.append(_check("issued_before_first_label", [f"the consensus store already holds {already} record(s) on this manifest"] if already else [], "the packet is taken before the consensus pass begins"))
    return checks


def build_adjudication_packet(root: Path, r1: str, r2: str, stem: str, declared: list[str]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The adjudication packet and, when every check passes, the stage packet it names."""
    unknown = [o for o in declared if o not in OPTIONS]
    if unknown:
        raise conflicts.PacketError(f"not an option of the taxonomy: {unknown}")
    not_runnable = [o for o in declared if OPTIONS[o]["implemented"].startswith("no")]
    if not_runnable:
        raise conflicts.PacketError(f"{not_runnable} is not implemented; no packet is issued under it")
    checks = adjudication_checks(root, r1, r2, stem)
    ok = all(c["status"] == "pass" for c in checks)
    stage_packet = conflicts.build_packet(root, conflicts.ADJUDICATION_RATER, "primary", stem) if ok else None
    packet: dict[str, Any] = {
        "schema": ADJ_PACKET_SCHEMA,
        "manifest": stem,
        "adjudicates": conflicts.parent_manifest(stem),
        "frames": len(json.loads(conflicts.manifest_path(root, stem).read_bytes())) if conflicts.manifest_path(root, stem).is_file() else None,
        "declared_options": {
            "options": declared,
            "said_by": "the owner, on the command line; this tool records the declaration and decides nothing",
            "decision_entry": "not written by this tool",
        },
        "raters_when_identified": {r: _rater_file(root, r) for r in (r1, r2)} if ok else {},
        "stage_packet_sha256": stage_packet["packet_sha256"] if stage_packet else None,
        "checks": checks,
        "ok": ok,
        "not_checked": [
            "that the manifest is the frames the two raters disagree on: this tool compares no answers; `make inter-rater-v2` on the two pass files recorded here rewrites the same bytes or it is not",
            "that neither rater has opened a judge's label for a frame of the manifest",
            "who sits at the keyboard during the pass",
        ],
    }
    conflicts._assert_answer_free(packet, "the adjudication packet")
    packet["packet_sha256"] = conflicts._sha(conflicts._canonical(packet))
    return packet, stage_packet


def entry_skeleton(packet: dict[str, Any], stage_packet: dict[str, Any]) -> str:
    """What the decision entry for this stage has to state, with what is known now filled in.
    Not an entry: it has no number, no date and no decision."""
    declared = packet["declared_options"]["options"]
    lines = [
        f"# Skeleton for the decision entry: consensus pass on {packet['manifest']}",
        "",
        "Written by `scripts/r2_adjudication.py packet`. This is not an entry. It decides nothing, has",
        "no number and no date, and every line marked OWNER is blank until the owner writes it.",
        "",
        f"- Options declared on the command line: {', '.join(declared) if declared else 'none'}. OWNER: confirm or replace, and say it was decided before the first consensus label.",
        f"- Adjudication manifest: `data/membership/{packet['manifest']}.json`, {packet['frames']} frames, SHA-256 `{stage_packet['stage']['manifest_sha256']}`, with its line in `{FROZEN_LOCK}`.",
        f"- Stage packet `{stage_packet['packet_sha256']}`; adjudication packet `{packet['packet_sha256']}`.",
        f"- Seeded order: `{stage_packet['order']['seed']}`, digest `{stage_packet['order']['order_sha256']}`.",
    ]
    for rater, record in packet["raters_when_identified"].items():
        lines.append(f"- `{record['file']}` ({rater}) when the frames were identified: {record['records']} records, SHA-256 `{record['sha256']}`; lock line: `{record['lock_sha256'] or 'none'}`.")
    for option in declared:
        o = OPTIONS[option]
        lines += [
            "",
            f"## {option}: {o['summary']}",
            "",
            f"- Exit condition: {o['exit_condition']}.",
            f"- Rests on: {', '.join(f'`{c}`' for c in o['rests_on']) or 'no check of this tooling'}.",
            f"- Reversed by a failure of kind: {', '.join(o['reversed_by']) or 'none defined'}. Also: {o['also_reversed_by']}.",
            f"- Then: {o['consequence']}. (Source: {o['consequence_source']}.)",
            "- OWNER: adopt, reword or reject the line above. Until an entry does, it is a proposal.",
        ]
    lines += [
        "",
        "## Now, before the first consensus label (OWNER)",
        "",
        "- the two packet digests above are in the entry, or in a dated note the entry will quote: ",
        "",
        "## At the end of the stage (OWNER fills in from the command below)",
        "",
        f"    make r2-stage-chain DIR=<dir> PIN_STAGE={stage_packet['packet_sha256']} PIN_ADJ={packet['packet_sha256']} PIN_REPORT=<SHA-256 of <dir>/import.json>",
        "",
        "Without the three digests the chain cannot tell a packet or a report from one issued again in its place",
        f"(`{ADVERSARIAL_PATH}`).",
        "",
        "- state: ; import report SHA-256: ; records in `data/labels/adjudication/primary.json`: ; its SHA-256: ",
        "- that neither rater opened a judge's label for a frame of the manifest before `complete` passed: ",
        "- who typed, and who was present: ",
    ]
    return "\n".join(lines) + "\n"


# --- the chain -----------------------------------------------------------------------------------


def _load(path: Path) -> Any:
    return json.loads(path.read_text()) if path.is_file() else None


def _comparable(report: dict[str, Any]) -> dict[str, Any]:
    return {k: report.get(k) for k in ("packet_sha256", "stage", "store", "C1_reseal", "C2_order", "summary", "ok")} | {
        "checks": [(c["check"], c["status"]) for c in report.get("checks", [])]
    }


PINS: dict[str, str] = {"stage": "stage_packet_is_the_one_pinned", "adjudication": "adjudication_packet_is_the_one_pinned", "report": "import_report_is_the_one_pinned"}


def _pin_checks(directory: Path, packet: Any, adj: Any, pins: dict[str, str]) -> list[Check]:
    """The digests the owner's entry holds, against what is in the directory. A packet carries
    its own digest, so an edit shows; a packet issued again does not, except against a pin."""
    found = {
        "stage": packet.get("packet_sha256") if isinstance(packet, dict) else None,
        "adjudication": adj.get("packet_sha256") if isinstance(adj, dict) else None,
        "report": conflicts._file_sha(directory / IMPORT_NAME),
    }
    unknown = sorted(set(pins) - set(PINS))
    if unknown:
        raise ValueError(f"pin(s) of nothing this chain holds: {unknown}")
    problems = {which: [] if found[which] == pins[which] else [f"the {which} {'report' if which == 'report' else 'packet'} in the directory is {'absent' if found[which] is None else 'not the one pinned'}"] for which in pins}
    checks: list[Check] = []
    if "stage" in pins:
        checks.append(_check("stage_packet_is_the_one_pinned", problems["stage"]))
    if "adjudication" in pins:
        checks.append(_check("adjudication_packet_is_the_one_pinned", problems["adjudication"]))
    if "report" in pins:
        checks.append(_check("import_report_is_the_one_pinned", problems["report"]))
    return checks


def verify_chain(root: Path, directory: Path, declared: list[str] | None = None, pins: dict[str, str] | None = None) -> dict[str, Any]:
    """A stage directory against the checkout as it is now, and against the digests the
    owner's entry holds when `pins` gives them."""
    packet = _load(directory / conflicts.PACKET_NAME)
    adj = _load(directory / ADJ_PACKET_NAME)
    saved = _load(directory / IMPORT_NAME)
    report: dict[str, Any] = {"schema": CHAIN_SCHEMA, "holds": {"stage_packet": packet is not None, "adjudication_packet": adj is not None, "import_report": saved is not None}}
    pinned = _pin_checks(directory, packet, adj, pins or {})
    report["pinned"] = sorted(pins or {})
    from_command_line = declared is not None
    if packet is None:
        report.update(checks=[_check("packet_intact", [f"no {conflicts.PACKET_NAME} in the directory"]), *pinned])
        return _finish_chain(report, declared or [], None)
    now = conflicts.import_check(root, packet, require_complete=saved is not None)
    checks: list[Check] = [*now["checks"], *pinned]
    packet_declares: list[str] | None = None
    stage = packet.get("stage", {}) if isinstance(packet, dict) else {}
    report["stage"] = stage
    report["packet_sha256"] = now.get("packet_sha256")
    void = any(c["status"] == "fail" and KINDS[CHECK_KIND[c["check"]]]["class"] == "void" for c in checks)

    if adj is not None:
        body = {k: v for k, v in adj.items() if k != "packet_sha256"} if isinstance(adj, dict) else {}
        intact = isinstance(adj, dict) and adj.get("schema") == ADJ_PACKET_SCHEMA and conflicts._sha(conflicts._canonical(body)) == adj.get("packet_sha256")
        checks.append(_check("adjudication_packet_intact", [] if intact else ["the adjudication packet's digest does not match its content"]))
        if intact:
            named = adj.get("stage_packet_sha256") == now.get("packet_sha256") and adj.get("ok") is True
            checks.append(_check("stage_packet_is_the_one_named", [] if named else ["the adjudication packet names another stage packet, or was issued with a failing check"]))
            moved = [f"{record['file']} is not the bytes the adjudication packet saw" for record in adj["raters_when_identified"].values() if conflicts._file_sha(root / record["file"]) != record["sha256"]]
            checks.append(_check("raters_as_identified", moved, "both raters' pass files are what they were when the disagreeing frames were identified"))
            if not void:
                name = f"data/membership/{adj['manifest']}.json"
                sealed = _lock_digest(root, name)
                checks.append(_check("manifest_sealed", [] if sealed is not None and sealed == stage.get("manifest_sha256") else [f"{name} has no line in {FROZEN_LOCK} for the packet's bytes"]))
            packet_declares = list(adj["declared_options"]["options"])
            if declared is None:
                declared = packet_declares

    if saved is not None and not void:
        stale = [] if isinstance(saved, dict) and _comparable(saved) == _comparable(now) else ["the report on disk differs from the import check run now with COMPLETE=1: the store, the log or the inputs moved after it was written, or the report was edited"]
        checks.append(_check("report_reproduces", stale, "the saved report is what the import check says of the checkout now"))
        report["import_report_sha256"] = conflicts._file_sha(directory / IMPORT_NAME)

    if not void and "store" in now:
        name = f"data/labels/{stage['rater']}/{stage['pass']}.json"
        known = {now["store"]["files"][stage["pass"]]["sha256_at_packet"]: "sealed_at_packet", now["store"]["files"][stage["pass"]]["sha256_now"]: "resealed_to_the_file_now"}
        lines = {lock: _lock_digest(root, name, lock) for lock in conflicts.LOCKS}
        report["lock"] = {lock: ("no_line" if digest is None else known.get(digest, "another_digest")) for lock, digest in lines.items()}
        named_at_packet = packet.get("baseline", {}).get("locks", {})
        lock_problems = [f"{lock} names {name} with a digest that is neither the packet's nor the file's" for lock, where in report["lock"].items() if where == "another_digest"]
        lock_problems += [f"{lock} named {name} when the packet was issued and has no line for it now" for lock, where in report["lock"].items() if where == "no_line" and name in named_at_packet.get(lock, [])]
        checks.append(_check("lock_line_is_a_known_digest", lock_problems))
        report["store"] = now["store"]

    if declared and not any(c["status"] == "fail" for c in checks):
        # asked only of a chain with nothing failing: a failing check already stops the checks
        # after it, and its own kind is the stage's state
        ran = {c["check"] for c in checks}
        missing = {option: sorted(set(OPTIONS[option]["rests_on"]) - ran) for option in declared}
        not_run = [f"{option} rests on {', '.join(names)}, not run here" for option, names in missing.items() if names]
        checks.append(_check("declared_option_checks_ran", not_run, "every check a declared option rests on was run"))

    report["checks"] = checks
    return _finish_chain(report, declared or [], packet_declares if from_command_line else None)


def chain_notes(chain: dict[str, Any]) -> list[str]:
    """What a state does not say, for the reader of the chain's last line."""
    notes: list[str] = []
    declaration = chain.get("declaration", {})
    if chain["state"] == "stands" and not chain["holds"]["import_report"]:
        notes.append("no import report is in the directory: the stage is not shown to have ended")
    if not declaration.get("in_force_here"):
        notes.append("no option is declared for this stage: no option's reversal is evaluated")
    if "adjudication_packet_declares" in declaration:
        packets = ", ".join(declaration["adjudication_packet_declares"]) or "none"
        reversed_ = ", ".join(declaration["options_reversed_under_the_packets_declaration"]) or "none"
        notes.append(f"the options on the command line replace the adjudication packet's ({packets}); under the packet's own, options reversed: {reversed_}")
    if not chain.get("pinned"):
        notes.append("no digest from the owner's entry was given: a packet or report issued again in place of the first is not told from it")
    return notes


def _finish_chain(report: dict[str, Any], declared: list[str], packet_declares: list[str] | None) -> dict[str, Any]:
    failed = [c["check"] for c in report["checks"] if c["status"] == "fail"]
    report["taxonomy"] = stage_state(failed, declared)
    report["state"] = report["taxonomy"]["state"]
    report["ok"] = report["state"] == "stands"
    report["declaration"] = {"in_force_here": declared, "source": "none" if not declared and packet_declares is None else ("command line" if packet_declares is not None or not report["holds"]["adjudication_packet"] else "adjudication packet")}
    if packet_declares is not None and sorted(packet_declares) != sorted(declared):
        # options given on the command line replace the packet's for this reading; what the
        # packet's own declaration would say of the same failures is kept beside it
        under = stage_state([name for name in failed if name != "declared_option_checks_ran"], packet_declares)
        report["declaration"]["adjudication_packet_declares"] = packet_declares
        report["declaration"]["options_reversed_under_the_packets_declaration"] = under["options_reversed"]
    conflicts._assert_answer_free(report, "the chain report")
    return report


# --- the owner's order of work, executed on placeholders ------------------------------------------

_DRY_START = datetime(2030, 1, 20, 12, 0, tzinfo=timezone.utc)
_DRY_ANSWERS = ("1", "y", "", "medium", "placeholder-note-not-a-label")
_DRY_R1, _DRY_R2 = "sim-r1", "sim-r2"
_DRY_ADJ = "V2-ADJUDICATE-153"
_DRY_ADJ_FRAMES = 6


@contextlib.contextmanager
def _scratch() -> Iterator[tuple[Path, dict[str, int]]]:
    """A copy of the frozen inputs with an empty label store; the labelling CLI's viewer, image
    fetch, keyboard and clock replaced for the duration, and put back."""
    import builtins

    tmp = Path(tempfile.mkdtemp(prefix="vernier-r2-adjudication-"))
    root = tmp / "repo"
    (root / "docs").mkdir(parents=True)
    for name in ("PREREG-V2.md", "PREREG-V2.md.sha256", "RUBRIC.md"):
        shutil.copy(_ROOT / "docs" / name, root / "docs" / name)
    shutil.copytree(_ROOT / "data" / "membership", root / "data" / "membership")
    for name in ("scripts", "src"):
        (root / name).symlink_to(_ROOT / name)
    (root / "data" / "labels").mkdir()
    (root / FROZEN_LOCK).write_text("")
    ticks, typed = {"n": 0}, {"n": 0}

    def _tick() -> datetime:
        ticks["n"] += 1
        return _DRY_START + timedelta(seconds=ticks["n"])

    def _input(*_args: object) -> str:
        typed["n"] += 1
        return _DRY_ANSWERS[(typed["n"] - 1) % len(_DRY_ANSWERS)]

    saved = {name: getattr(cli_mod, name) for name in ("_LABEL_STORE_ROOT", "image_bytes_for", "_show_frame", "_now")}
    saved_input, saved_stdout = builtins.input, sys.stdout
    try:
        cli_mod._LABEL_STORE_ROOT = root / "data" / "labels"
        setattr(cli_mod, "image_bytes_for", lambda frame: b"\xff\xd8\xff placeholder, not an image")  # noqa: B010
        setattr(cli_mod, "_show_frame", lambda image_bytes: None)  # noqa: B010
        setattr(cli_mod, "_now", _tick)  # noqa: B010
        builtins.input = _input
        yield root, typed
    finally:
        for name, value in saved.items():
            setattr(cli_mod, name, value)
        builtins.input, sys.stdout = saved_input, saved_stdout
        shutil.rmtree(tmp, ignore_errors=True)


def _type(root: Path, rater: str, stem: str, n: int) -> int:
    """The labelling CLI itself, with the stub at the keyboard. Its screen output is dropped."""
    manifest = conflicts.manifest_path(root, stem)
    out = sys.stdout
    with open("/dev/null", "w") as sink:
        sys.stdout = sink
        try:
            return cli_mod.main(["--rater", rater, "--pass", "primary", "--frame-manifest", str(manifest), "--stop-after", str(n)])
        finally:
            sys.stdout = out


def _seal(root: Path, name: str) -> None:
    """A lock line, as `check_frozen.py --write` adds one or as the owner replaces one."""
    lock = root / FROZEN_LOCK
    kept = [line for line in lock.read_text().splitlines() if not line.endswith(f"  {name}")]
    lock.write_text("\n".join([*kept, f"{conflicts._file_sha(root / name)}  {name}"]) + "\n")


def _step(steps: list[dict[str, Any]], scenario: str, what: str, expected: str, observed: str) -> None:
    steps.append({"scenario": scenario, "step": what, "expected": expected, "observed": observed, "status": "as_expected" if expected == observed else "differs"})


def _chain_step(steps: list[dict[str, Any]], scenario: str, what: str, expected: str, root: Path, directory: Path, declared: list[str] | None = None) -> dict[str, Any]:
    chain = verify_chain(root, directory, declared)
    failed = ",".join(chain["taxonomy"]["failed_checks"]) or "none"
    reversed_ = ",".join(chain["taxonomy"]["options_reversed"]) or "none"
    _step(steps, scenario, what, expected, f"{chain['state']}; failed: {failed}; options reversed: {reversed_}")
    return chain


def _write_stage(directory: Path, packet: dict[str, Any]) -> None:
    directory.mkdir(parents=True)
    (directory / conflicts.PACKET_NAME).write_text(conflicts.render(packet))


def _save_import(root: Path, directory: Path) -> str:
    packet = json.loads((directory / conflicts.PACKET_NAME).read_text())
    report = conflicts.import_check(root, packet, require_complete=True)
    (directory / IMPORT_NAME).write_text(conflicts.render(report))
    return "ok" if report["ok"] else "fails: " + ",".join(c["check"] for c in report["checks"] if c["status"] == "fail")


def dry_run() -> dict[str, Any]:
    """C1-B on an extension stage and C2-B on a consensus stage, start to end, then each way the
    taxonomy says they are reversed. Statuses and counts are kept; no digest and no answer."""
    steps: list[dict[str, Any]] = []
    with _scratch() as (root, typed):
        stages = root.parent / "stages"
        r2_file = f"data/labels/{_DRY_R2}/primary.json"

        # -- C1-B: a sealed first stage, then the extension appended to the same file ----------
        s = "C1-B extension stage"
        _step(steps, s, f"both placeholder raters type every frame of V2-R2-153; {r2_file} gets a lock line", "exit 0, exit 0", f"exit {_type(root, _DRY_R1, 'V2-R2-153', 153)}, exit {_type(root, _DRY_R2, 'V2-R2-153', 153)}")
        _seal(root, r2_file)
        ext = stages / "ext"
        packet = conflicts.build_packet(root, _DRY_R2, "primary", "V2-EXTRA-117")
        _write_stage(ext, packet)
        _step(steps, s, "make r2-stage-packet RATER=sim-r2 MANIFEST=V2-EXTRA-117", "C1 applies, C2 does not", f"C1 {'applies' if packet['conflicts']['C1']['applies'] else 'does not'}, C2 {'applies' if packet['conflicts']['C2']['applies'] else 'does not'}")
        _chain_step(steps, s, "make r2-stage-chain before the first label", "stands; failed: none; options reversed: none", root, ext, ["C1-B"])
        _type(root, _DRY_R2, "V2-EXTRA-117", 40)
        _step(steps, s, "after a first session of 40: make r2-import-check COMPLETE=1", "fails: complete", _save_import(root, ext))
        (ext / IMPORT_NAME).unlink()
        _chain_step(steps, s, "make r2-stage-chain mid-stage, no report saved", "stands; failed: none; options reversed: none", root, ext, ["C1-B"])
        _type(root, _DRY_R2, "V2-EXTRA-117", 117)
        _step(steps, s, "after the last session: make r2-import-check COMPLETE=1 OUT=import.json", "ok", _save_import(root, ext))
        chain = _chain_step(steps, s, "make r2-stage-chain before the lock line is replaced", "stands; failed: none; options reversed: none", root, ext, ["C1-B"])
        _step(steps, s, "the lock still names the digest sealed at the packet; records went from 153 to 270", "sealed_at_packet, 153, 270", f"{chain['lock'][FROZEN_LOCK]}, {chain['store']['records_at_packet']}, {chain['store']['records_now']}")
        _seal(root, r2_file)
        chain = _chain_step(steps, s, "the owner replaces the lock line; make r2-stage-chain again", "stands; failed: none; options reversed: none", root, ext, ["C1-B"])
        _step(steps, s, "the lock now names the file as it is", "resealed_to_the_file_now", str(chain["lock"][FROZEN_LOCK]))

        # -- C2-B: the consensus pass on a stand-in manifest -----------------------------------
        s = "C2-B consensus stage"
        records = json.loads(conflicts.manifest_path(root, "V2-R2-153").read_text())
        stand_in = sorted(records, key=lambda r: str(r["frame_id"]))[:_DRY_ADJ_FRAMES]
        conflicts.manifest_path(root, _DRY_ADJ).write_text(json.dumps(stand_in, indent=2) + "\n")
        early, _ = build_adjudication_packet(root, _DRY_R1, _DRY_R2, _DRY_ADJ, ["C2-B"])
        _step(steps, s, "make r2-adjudication-packet before the manifest has its lock line", "refused: manifest_sealed", "refused: " + ",".join(c["check"] for c in early["checks"] if c["status"] == "fail"))
        _seal(root, f"data/membership/{_DRY_ADJ}.json")
        try:
            build_adjudication_packet(root, _DRY_R1, _DRY_R2, _DRY_ADJ, ["C2-C"])
            observed = "issued"
        except conflicts.PacketError:
            observed = "refused"
        _step(steps, s, "make r2-adjudication-packet C2=C2-C, an option that is not implemented", "refused", observed)
        adj, stage_packet = build_adjudication_packet(root, _DRY_R1, _DRY_R2, _DRY_ADJ, ["C2-B"])
        assert stage_packet is not None
        cons = stages / "consensus"
        _write_stage(cons, stage_packet)
        (cons / ADJ_PACKET_NAME).write_text(conflicts.render(adj))
        _step(steps, s, "make r2-adjudication-packet R1=sim-r1 R2=sim-r2 C2=C2-B", "issued, every check passing, C2 applies", f"{'issued' if adj['ok'] else 'refused'}, {'every check passing' if adj['ok'] else 'a check failing'}, C2 {'applies' if stage_packet['conflicts']['C2']['applies'] else 'does not'}")
        _type(root, conflicts.ADJUDICATION_RATER, _DRY_ADJ, _DRY_ADJ_FRAMES)
        _step(steps, s, "the consensus pass, then make r2-import-check COMPLETE=1 OUT=import.json", "ok", _save_import(root, cons))
        _chain_step(steps, s, "make r2-stage-chain", "stands; failed: none; options reversed: none", root, cons)

        # -- reversals, each on a copy of the finished scratch checkout ------------------------
        s = "reversal"
        snapshot = root.parent / "snapshot"
        shutil.copytree(root / "data", snapshot / "data")
        shutil.copy(root / FROZEN_LOCK, snapshot / "FROZEN.sha256")

        def restore() -> None:
            shutil.rmtree(root / "data")
            shutil.copytree(snapshot / "data", root / "data")
            shutil.copy(snapshot / "FROZEN.sha256", root / FROZEN_LOCK)

        adj_file = root / "data" / "labels" / conflicts.ADJUDICATION_RATER / "primary.json"
        ext_file = root / r2_file

        def tamper_swap(path: Path) -> None:
            rows = json.loads(path.read_text())
            rows[-1], rows[-2] = rows[-2], rows[-1]
            path.write_text(json.dumps(rows))

        def tamper_append_outside_cli(path: Path) -> None:
            rows = json.loads(path.read_text())
            path.write_bytes(path.read_bytes()[:-1] + b"," + json.dumps(rows[0]).encode() + b"]")

        def tamper_early_record(path: Path) -> None:
            rows = json.loads(path.read_text())
            rows[0]["seconds_spent"] += 1
            path.write_text(json.dumps(rows))

        def tamper_log(path: Path) -> None:
            log = path.parent / AUDIT_LOG_NAME
            lines = log.read_text().splitlines()
            log.write_text("\n".join(lines[:-3] + lines[-2:]) + "\n")

        cases: list[tuple[str, Path, list[str] | None, Any, str]] = [
            ("C1-B: a record sealed at the packet is changed", ext, ["C1-B"], lambda: tamper_early_record(ext_file), "reversed; failed: grew_only,report_reproduces; options reversed: C1-B"),
            ("C1-B: a record is appended without the labelling CLI", ext, ["C1-B"], lambda: tamper_append_outside_cli(ext_file), "reversed; failed: added_records,added_records_attested,lock_line_is_a_known_digest,report_reproduces; options reversed: C1-B"),
            ("C1-B: an event is cut from the audit log", ext, ["C1-B"], lambda: tamper_log(ext_file), "reversed; failed: log_extends_packet,report_reproduces; options reversed: C1-B"),
            ("C1-B: the lock line is replaced with a digest of something else", ext, ["C1-B"], lambda: (root / FROZEN_LOCK).write_text(f"{'0' * 64}  {r2_file}\n"), "reversed; failed: lock_line_is_a_known_digest; options reversed: C1-B"),
            ("C2-B: two consensus records change places", cons, None, lambda: tamper_swap(adj_file), "reversed; failed: added_records,added_records_attested,report_reproduces,seeded_order; options reversed: C2-B"),
            ("C2-B: a rater's pass file changes after the frames were identified", cons, None, lambda: tamper_early_record(root / "data" / "labels" / _DRY_R1 / "primary.json"), "reversed; failed: raters_as_identified; options reversed: C2-B"),
            ("C2-B: the adjudication manifest loses a frame", cons, None, lambda: conflicts.manifest_path(root, _DRY_ADJ).write_text(json.dumps(stand_in[:-1], indent=2) + "\n"), "void; failed: inputs_unchanged; options reversed: none"),
            ("C2-A declared instead: the same swap reverses no declared option", cons, ["C2-A"], lambda: tamper_swap(adj_file), "reversed; failed: added_records,added_records_attested,report_reproduces,seeded_order; options reversed: none"),
        ]
        for what, directory, declared, tamper, expected in cases:
            tamper()
            _chain_step(steps, s, what, expected, root, directory, declared)
            restore()
        (cons / IMPORT_NAME).unlink()
        # a stage that has not ended: the consensus store as it was two labels earlier cannot be
        # rebuilt without the CLI, so the unfinished state is shown on a fresh packet instead
        fresh = stages / "consensus-unfinished"
        shutil.rmtree(root / "data" / "labels" / conflicts.ADJUDICATION_RATER)
        adj2, stage2 = build_adjudication_packet(root, _DRY_R1, _DRY_R2, _DRY_ADJ, ["C2-B"])
        assert stage2 is not None
        _write_stage(fresh, stage2)
        (fresh / ADJ_PACKET_NAME).write_text(conflicts.render(adj2))
        _type(root, conflicts.ADJUDICATION_RATER, _DRY_ADJ, _DRY_ADJ_FRAMES - 2)
        _save_import(root, fresh)
        _chain_step(steps, s, "C2-B: the pass stops 2 frames short and a report is saved", "unfinished; failed: complete; options reversed: none", root, fresh)
        placeholder_records = typed["n"] // len(_DRY_ANSWERS)
    real = sorted(p.name for p in (_ROOT / "data" / "labels").iterdir() if p.is_dir())
    return {
        "schema": DRYRUN_SCHEMA,
        "written_by": "scripts/r2_adjudication.py dry-run",
        "what": "the owner's order of work for C1-B and C2-B and each reversal, executed in a scratch directory by the labelling CLI with a stub typing fixed placeholder answers under made-up rater ids. No person answered; a placeholder record is not a label; nothing here is a result, and nothing was decided",
        "placeholder": {
            "rater_ids": [_DRY_R1, _DRY_R2, conflicts.ADJUDICATION_RATER],
            "keystrokes_per_frame": "the same five for every frame, so the two placeholder raters differ on no frame",
            "adjudication_manifest": f"a stand-in: the first {_DRY_ADJ_FRAMES} records of V2-R2-153 by frame id; no pair of raters disagreed on anything to produce it",
            "placeholder_records_typed": placeholder_records,
            "first_rater_labels_read": 0,
            "judge_outputs_read": 0,
        },
        "repository_label_store_rater_directories": real,
        "steps": steps,
        "summary": {"steps": len(steps), "as_expected": sum(1 for x in steps if x["status"] == "as_expected"), "differs": sum(1 for x in steps if x["status"] != "as_expected")},
    }


# --- adversarial dry runs: what a stage directory can be made to say -----------------------------

ADVERSARIAL_SCHEMA = "vernier.r2_adjudication_adversarial/1"
ADVERSARIAL_PATH = "docs/R2-ADJUDICATION-ADVERSARIAL.json"
OUTCOMES: dict[str, str] = {
    "caught": "the chain's state or its notes say what happened, with no digest from the owner's entry",
    "not_caught_without_a_pin": "run with no digest from the owner's entry, the chain reads the directory as standing, or reports no option reversed",
    "caught_with_a_pin": "the same alteration, with the digest the owner's entry holds: the chain refuses the directory",
    "masked_by_precedence": "the chain reports void, which comes before reversed: the alteration is not named and no option is reported reversed",
}

# case, what is done, stage, options on the command line (None: the packet's), pins given, the
# chain's line it is held to, the outcome class
_ADVERSARIAL_EXPECTED: dict[str, tuple[str, str]] = {
    "A1": ("reversed; failed: added_records,added_records_attested,report_reproduces,seeded_order; options reversed: none; under the packet's declaration: C2-B", "caught"),
    "A2": ("stands; failed: none; options reversed: none", "not_caught_without_a_pin"),
    "A3": ("void; failed: adjudication_packet_is_the_one_pinned; options reversed: none", "caught_with_a_pin"),
    "A4": ("reversed; failed: added_records,added_records_attested,report_reproduces,seeded_order; options reversed: none", "not_caught_without_a_pin"),
    "A5": ("void; failed: added_records,added_records_attested,adjudication_packet_is_the_one_pinned,seeded_order; options reversed: none", "caught_with_a_pin"),
    "A6": ("unfinished; failed: declared_option_checks_ran; options reversed: none", "caught"),
    "A7": ("void; failed: inputs_unchanged; options reversed: none", "masked_by_precedence"),
    "A8": ("stands; failed: none; options reversed: none", "not_caught_without_a_pin"),
    "A9": ("reversed; failed: import_report_is_the_one_pinned; options reversed: C2-B", "caught_with_a_pin"),
    "A10": ("reversed; failed: lock_line_is_a_known_digest; options reversed: C1-B", "caught"),
    "A11": ("reversed; failed: lock_line_is_a_known_digest; options reversed: C1-B", "caught"),
    "A12": ("stands; failed: none; options reversed: none", "not_caught_without_a_pin"),
    "A13": ("void; failed: stage_packet_is_the_one_pinned; options reversed: none", "caught_with_a_pin"),
    "A14": ("unfinished; failed: declared_option_checks_ran; options reversed: none", "caught"),
}


def adversarial() -> dict[str, Any]:
    """Each case alters a finished placeholder stage the way someone who wanted the chain to
    say `stands`, or to reverse nothing, would, and records what the chain then says. A case is
    held to the line written for it above; its class says whether that line is a catch."""
    cases: list[dict[str, Any]] = []
    with _scratch() as (root, typed):
        stages = root.parent / "stages"
        r2_file = f"data/labels/{_DRY_R2}/primary.json"
        _type(root, _DRY_R1, "V2-R2-153", 153)
        _type(root, _DRY_R2, "V2-R2-153", 153)
        _seal(root, r2_file)
        ext = stages / "ext"
        ext_packet = conflicts.build_packet(root, _DRY_R2, "primary", "V2-EXTRA-117")
        _write_stage(ext, ext_packet)
        _type(root, _DRY_R2, "V2-EXTRA-117", 117)
        _save_import(root, ext)
        records = json.loads(conflicts.manifest_path(root, "V2-R2-153").read_text())
        stand_in = sorted(records, key=lambda r: str(r["frame_id"]))[:_DRY_ADJ_FRAMES]
        conflicts.manifest_path(root, _DRY_ADJ).write_text(json.dumps(stand_in, indent=2) + "\n")
        _seal(root, f"data/membership/{_DRY_ADJ}.json")
        adj, stage_packet = build_adjudication_packet(root, _DRY_R1, _DRY_R2, _DRY_ADJ, ["C2-B"])
        assert stage_packet is not None
        cons = stages / "consensus"
        _write_stage(cons, stage_packet)
        (cons / ADJ_PACKET_NAME).write_text(conflicts.render(adj))
        _type(root, conflicts.ADJUDICATION_RATER, _DRY_ADJ, _DRY_ADJ_FRAMES)
        _save_import(root, cons)
        # what an entry written at the end of each honest stage would hold
        entry = {
            "ext": {"stage": ext_packet["packet_sha256"], "report": conflicts._file_sha(ext / IMPORT_NAME)},
            "cons": {"stage": stage_packet["packet_sha256"], "adjudication": adj["packet_sha256"], "report": conflicts._file_sha(cons / IMPORT_NAME)},
        }
        honest = [verify_chain(root, d, o, entry[k])["state"] for k, d, o in (("ext", ext, ["C1-B"]), ("cons", cons, None))]

        snapshot = root.parent / "snapshot"
        shutil.copytree(root / "data", snapshot / "data")
        shutil.copytree(stages, snapshot / "stages")
        shutil.copy(root / FROZEN_LOCK, snapshot / "FROZEN.sha256")

        def restore() -> None:
            for path, saved in ((root / "data", snapshot / "data"), (stages, snapshot / "stages")):
                shutil.rmtree(path)
                shutil.copytree(saved, path)
            shutil.copy(snapshot / "FROZEN.sha256", root / FROZEN_LOCK)

        adj_file = root / "data" / "labels" / conflicts.ADJUDICATION_RATER / "primary.json"
        r1_file = root / "data" / "labels" / _DRY_R1 / "primary.json"

        def swap() -> None:
            rows = json.loads(adj_file.read_text())
            rows[-1], rows[-2] = rows[-2], rows[-1]
            adj_file.write_text(json.dumps(rows))

        def touch_rater() -> None:
            rows = json.loads(r1_file.read_text())
            rows[0]["seconds_spent"] += 1
            r1_file.write_text(json.dumps(rows))

        def redeclare() -> None:
            body = {k: v for k, v in json.loads((cons / ADJ_PACKET_NAME).read_text()).items() if k != "packet_sha256"}
            body["declared_options"] = {**body["declared_options"], "options": ["C2-A"]}
            body["packet_sha256"] = conflicts._sha(conflicts._canonical(body))
            (cons / ADJ_PACKET_NAME).write_text(conflicts.render(body))

        def reissue_consensus() -> None:
            """The pass typed again from nothing, under a packet and a report issued again."""
            shutil.rmtree(adj_file.parent)
            again, stage_again = build_adjudication_packet(root, _DRY_R1, _DRY_R2, _DRY_ADJ, ["C2-B"])
            assert stage_again is not None
            (cons / conflicts.PACKET_NAME).write_text(conflicts.render(stage_again))
            (cons / ADJ_PACKET_NAME).write_text(conflicts.render(again))
            _type(root, conflicts.ADJUDICATION_RATER, _DRY_ADJ, _DRY_ADJ_FRAMES)
            _save_import(root, cons)

        def rebaseline_ext() -> None:
            """A sealed record changed, then the stage packet and the report issued again."""
            rows = json.loads((root / r2_file).read_text())
            rows[0]["seconds_spent"] += 1
            (root / r2_file).write_text(json.dumps(rows))
            (ext / IMPORT_NAME).unlink()
            (ext / conflicts.PACKET_NAME).write_text(conflicts.render(conflicts.build_packet(root, _DRY_R2, "primary", "V2-EXTRA-117")))

        def stop_short() -> None:
            shutil.rmtree(adj_file.parent)
            again, stage_again = build_adjudication_packet(root, _DRY_R1, _DRY_R2, _DRY_ADJ, ["C2-B"])
            assert stage_again is not None
            (cons / conflicts.PACKET_NAME).write_text(conflicts.render(stage_again))
            (cons / ADJ_PACKET_NAME).write_text(conflicts.render(again))
            _type(root, conflicts.ADJUDICATION_RATER, _DRY_ADJ, _DRY_ADJ_FRAMES - 2)
            (cons / IMPORT_NAME).unlink()

        def lose_frame() -> None:
            conflicts.manifest_path(root, _DRY_ADJ).write_text(json.dumps(stand_in[:-1], indent=2) + "\n")

        def drop_adj() -> None:
            (cons / ADJ_PACKET_NAME).unlink()

        def reseal() -> None:
            _seal(root, r2_file)

        def drop_lock_line() -> None:
            kept = [line for line in (root / FROZEN_LOCK).read_text().splitlines() if not line.endswith(f"  {r2_file}")]
            (root / FROZEN_LOCK).write_text("".join(line + "\n" for line in kept))

        def then(*steps: Callable[[], None]) -> Callable[[], None]:
            def run() -> None:
                for step in steps:
                    step()

            return run

        plan: list[tuple[str, str, str, list[str] | None, list[str], Callable[[], None]]] = [
            ("A1", "C2-B: two consensus records change places, and the chain is run with C2-A on the command line", "cons", ["C2-A"], [], swap),
            ("A2", "C2-B: a rater's pass file changes after the frames were identified, and the adjudication packet is removed from the directory", "cons", None, [], then(touch_rater, drop_adj)),
            ("A3", "the same, with the adjudication packet's digest from the entry", "cons", None, ["adjudication"], then(touch_rater, drop_adj)),
            ("A4", "C2-B: the adjudication packet is rewritten to declare C2-A with its digest recomputed, then two consensus records change places", "cons", None, [], then(redeclare, swap)),
            ("A5", "the same, with the adjudication packet's digest from the entry", "cons", None, ["adjudication"], then(redeclare, swap)),
            ("A6", "C2-B: the pass stops 2 frames short and no report is saved", "cons", None, [], stop_short),
            ("A7", "C2-B: two consensus records change places and the adjudication manifest loses a frame", "cons", None, [], then(swap, lose_frame)),
            ("A8", "C2-B: the consensus pass is discarded and typed again under a stage packet, an adjudication packet and a report issued again", "cons", None, [], reissue_consensus),
            ("A9", "the same, with the report's digest from the entry", "cons", None, ["report"], reissue_consensus),
            ("A10", "C1-B: the lock line that named the pass file at the packet is removed", "ext", ["C1-B"], [], drop_lock_line),
            ("A11", "C1-B: a record sealed at the packet is changed, the saved report is removed and the stage packet is issued again over the changed file", "ext", ["C1-B"], [], rebaseline_ext),
            ("A12", "the same, and the lock line is replaced with the changed file's digest, as the owner's own step under C1-B does", "ext", ["C1-B"], [], then(rebaseline_ext, reseal)),
            ("A13", "the same, with the stage packet's digest from the entry", "ext", ["C1-B"], ["stage"], then(rebaseline_ext, reseal)),
            ("A14", "C2-B on the command line for a consensus directory whose adjudication packet was removed, nothing else touched", "cons", ["C2-B"], [], drop_adj),
        ]
        for case, what, where, declared, pinned, tamper in plan:
            tamper()
            directory = ext if where == "ext" else cons
            chain = verify_chain(root, directory, declared, {which: entry[where][which] for which in pinned})
            failed = ",".join(chain["taxonomy"]["failed_checks"]) or "none"
            observed = f"{chain['state']}; failed: {failed}; options reversed: {','.join(chain['taxonomy']['options_reversed']) or 'none'}"
            under = chain["declaration"].get("options_reversed_under_the_packets_declaration")
            if under is not None:
                observed += f"; under the packet's declaration: {','.join(under) or 'none'}"
            expected, outcome = _ADVERSARIAL_EXPECTED[case]
            cases.append(
                {
                    "case": case,
                    "what_is_done": what,
                    "stage": "C1-B extension stage" if where == "ext" else "C2-B consensus stage",
                    "options_on_the_command_line": declared if declared is not None else "none: the adjudication packet's",
                    "digests_given_from_the_entry": pinned or "none",
                    "held_to": expected,
                    "observed": observed,
                    "status": "as_expected" if expected == observed else "differs",
                    "outcome": outcome,
                    "notes_printed": len(chain_notes(chain)),
                }
            )
            restore()
        placeholder_records = typed["n"] // len(_DRY_ANSWERS)
    by_outcome = {name: sorted((c["case"] for c in cases if c["outcome"] == name), key=lambda c: int(c[1:])) for name in OUTCOMES}
    return {
        "schema": ADVERSARIAL_SCHEMA,
        "written_by": "scripts/r2_adjudication.py adversarial",
        "what": "a finished placeholder stage altered the way someone who wanted the chain to say stands, or to reverse nothing, would alter it, and what the chain then says. Executed in a scratch directory by the labelling CLI with a stub typing fixed placeholder answers under made-up rater ids. No person answered; a placeholder record is not a label; nothing here is a result, and nothing was decided",
        "honest_stages_with_every_digest_from_the_entry": honest,
        "outcomes": OUTCOMES,
        "cases": cases,
        "by_outcome": by_outcome,
        "not_tried": [
            "the pass file, the audit log, both packets and the report rewritten together with a forged log chain, before any digest reached an entry: docs/R2-CONFLICTS.md names it as a limit, and a pin does not help when the entry is written afterwards",
            "anything about who typed, who was present, or whether a rater opened a judge's label: no program sees it",
            "a stage run by scripts/inter_rater_v2.py on real disagreements: the manifest here is a stand-in",
        ],
        "placeholder": {"rater_ids": [_DRY_R1, _DRY_R2, conflicts.ADJUDICATION_RATER], "placeholder_records_typed": placeholder_records, "first_rater_labels_read": 0, "judge_outputs_read": 0},
        "repository_label_store_rater_directories": sorted(p.name for p in (_ROOT / "data" / "labels").iterdir() if p.is_dir()),
        "summary": {"cases": len(cases), "as_expected": sum(1 for c in cases if c["status"] == "as_expected"), "differs": sum(1 for c in cases if c["status"] != "as_expected")},
    }


# --- the owner's packet ----------------------------------------------------------------------------

OWNER_PACKET_PATH = "docs/R2-OWNER-PACKET.md"
POWER_PATH = "docs/R2-POWER-DESIGN.json"


def _span(runs: list[list[int]]) -> str:
    return ", ".join(str(a) if a == b else f"{a} to {b}" for a, b in runs) or "none"


def owner_packet(root: Path) -> str:
    """One page for the owner, written from the three committed records and the taxonomy. Every
    figure is read from a record named beside it; nothing is decided and no line is filled in."""
    design_record = json.loads((root / DESIGN_PATH).read_text())["r2_g1_design"]
    power = json.loads((root / POWER_PATH).read_text())
    hostile = json.loads((root / ADVERSARIAL_PATH).read_text())
    lines = [
        "# R2: the owner's packet for C1, C2 and the consensus pass",
        "",
        f"Generated by `make r2-owner-packet` from `{DESIGN_PATH}`, `{POWER_PATH}`, `{ADVERSARIAL_PATH}` and the",
        "taxonomy in `scripts/r2_adjudication.py`; `make check-r2-owner-packet` compares. Do not edit it by hand.",
        "`docs/PREREG-V2.md` is the specification and wins over this page; `docs/R2-RUNBOOK.md` is the order of a",
        "labelling day; `docs/R2-CONFLICTS.md` states the conflicts; `docs/R2-ADJUDICATION.md` explains every term here.",
        "",
        "**No second-rater label, extension label or consensus label exists. This page decides nothing, states no",
        "result and predicts none.** Every figure below is arithmetic on hypothetical second raters. The second rater",
        "does not read this page before or during labelling: it states the first rater's category counts.",
        "",
        "## 1. What only the owner can decide, before the first label of the stage it governs",
        "",
        "| option | what it is | rests on | reversed by a failure of kind | then |",
        "|---|---|---|---|---|",
    ]
    for name, option in OPTIONS.items():
        if option["implemented"].startswith("no"):
            lines.append(f"| {name} | {option['summary']} | not implemented; a packet is refused under it | | |")
            continue
        lines.append(f"| {name} | {option['summary']} | {', '.join(f'`{c}`' for c in option['rests_on']) or 'no check of this tooling'} | {', '.join(option['reversed_by']) or 'none'} | {option['consequence']} |")
    lines += [
        "",
        "OWNER, in a `docs/DECISIONS.md` entry dated before the stage's first label: C1 option: ____ ; C2 option: ____ ;",
        "for each, the consequence line adopted, reworded or rejected: ____",
        "",
        "## 2. The stages, and what each is held to",
        "",
        "| stage | who | pass | manifest | C1 | C2 |",
        "|---|---|---|---|---|---|",
        *[f"| {s['id']} | {s['rater']} | {s['pass']} | `{s['manifest']}` | {s['C1']} | {s['C2']} |" for s in STAGES],
        "",
        "Per stage, in this order (each command is a Makefile target; `<dir>` is outside `data/labels/`):",
        "",
        "1. Before the first label: `make r2-stage-packet` for a rater's stage, or `make r2-adjudication-packet` for a",
        "   consensus stage (after `make inter-rater-v2` has written the manifest and it has its lock line). Copy the",
        "   packet digests it prints into the entry **now**, not at the end of the stage.",
        "2. The sessions, through the labelling CLI only.",
        "3. `make r2-import-check PACKET=<dir>/packet.json COMPLETE=1 OUT=<dir>/import.json`; copy the SHA-256 of",
        "   `import.json` into the entry.",
        "4. `make r2-stage-chain DIR=<dir> PIN_STAGE=<sha256> PIN_REPORT=<sha256>`, and `PIN_ADJ=<sha256>` on a consensus",
        "   stage, with the digests as the entry holds them. The stage's state is its last line; anything but `stands` goes into the entry as it is.",
        "5. Under C1-B only, and only on `stands`: replace the lock line, then run step 4 again.",
        "",
        "## 3. What the chain can and cannot be made to say",
        "",
        f"`{ADVERSARIAL_PATH}`: {hostile['summary']['cases']} alterations of a finished placeholder stage, each by someone who wants",
        "the chain to say `stands` or to reverse nothing.",
        "",
        "| case | what is done | digests from the entry | the chain says | outcome |",
        "|---|---|---|---|---|",
    ]
    for case in hostile["cases"]:
        pins = case["digests_given_from_the_entry"]
        lines.append(f"| {case['case']} | {case['what_is_done']} | {', '.join(pins) if isinstance(pins, list) else pins} | {case['observed']} | {case['outcome'].replace('_', ' ')} |")
    lines += [
        "",
        *[f"- **{name.replace('_', ' ')}** ({', '.join(hostile['by_outcome'][name]) or 'no case'}): {text}." for name, text in OUTCOMES.items()],
        "",
        "What follows for the owner: a digest written into the entry when the packet is issued is the only thing that",
        "tells a packet from one issued again in its place; `void` is not milder than `reversed`, it says the directory",
        "attests nothing; options given on the chain's command line replace the packet's declaration for that reading,",
        "and the chain prints what the packet's own would have reversed. Not tried, and not checkable by a program:",
        "",
        *[f"- {item}." for item in hostile["not_tried"]],
        "",
        "## 4. What R2-G1 will be able to say at 153 frames",
        "",
        f"From `{DESIGN_PATH}` and `{POWER_PATH}`. The bar is AC1 at or above 0.70 on the point estimate, on both tasks.",
        "",
        "| task | bar met whatever the answers, up to this many disagreeing frames | bar met by no answers from | source |",
        "|---|---|---|---|",
    ]
    manipulation = design_record["tolerance"]["active_manipulation"]
    hands = power["ternary_tolerance_exact"]
    key_a, key_b = "bar_met_by_every_answer_vector_up_to_disagreeing_frames", "bar_met_by_no_answer_vector_from_disagreeing_frames"
    lines += [
        f"| active manipulation | {manipulation[key_a]} | {manipulation[key_b]} | `{DESIGN_PATH}`, exact |",
        f"| ternary hand count | {hands[key_a]} | {hands[key_b]} | `{POWER_PATH}`, exact; the earlier outer bounds were {hands['outer_bounds_were'][0]} and {hands['outer_bounds_were'][1]} |",
        "",
        "The registration gives a pass whose interval reaches below the bar its own sentence (\"passing with an interval",
        "that does not exclude failure\"). On one hypothetical table per count of disagreeing frames, the registered",
        "bootstrap interval gives each sentence at these counts:",
        "",
        "| task | where the disagreeing frames fall | passes, interval above the bar | passes, interval does not exclude failure | fails, interval reaches the bar | fails, interval below the bar |",
        "|---|---|---|---|---|---|",
    ]
    sentences = sorted(next(iter(power["interval_at_the_bar"]["active_manipulation"].values()))["disagreeing_frames_by_sentence"], reverse=True)
    for task in ("active_manipulation", "ternary_hand_count"):
        for model, sweep in power["interval_at_the_bar"][task].items():
            bands = sweep["disagreeing_frames_by_sentence"]
            lines.append(f"| {task.replace('_', ' ')} | {model.replace('_', ' ')} | " + " | ".join(_span(bands[s]) for s in sentences) + " |")
    lines += [
        "",
        f"Limits, as the record states them: {power['interval_at_the_bar']['limits']}.",
        "",
        "## 5. What R2-G2 will be able to say",
        "",
        "The verdict *replicated* needs the over-call rate above the under-call rate and a two-sided Fisher exact p below",
        f"0.05. `{POWER_PATH}`, key `r2_g2_power`: the smallest over-call rate (percent, on a grid of whole percents) at",
        "which the verdict is reached with probability at least 0.8, by how many of the 153 frames the reference answers",
        "no and by under-call rate. The rates are a grid; none was measured, and no rate is claimed to be likely.",
        "",
        "| reference-no frames | " + " | ".join(f"under-call {r['undercall_rate_percent']}%" for r in power["r2_g2_power"]["by_reference_no_frames"][0]["by_undercall_rate"]) + " |",
        "|---|" + "---|" * len(power["r2_g2_power"]["by_reference_no_frames"][0]["by_undercall_rate"]),
    ]
    marks = {v: k.replace("_", " ") for k, v in power["r2_g2_power"]["first_rater_reference_no_frames"].items()}
    for block in power["r2_g2_power"]["by_reference_no_frames"]:
        k = block["reference_no_frames"]
        label = f"{k} (the first rater's count, {marks[k]})" if k in marks else str(k)
        lines.append(f"| {label} | " + " | ".join(str(r["smallest_overcall_rate_percent_with_p_replicated_at_least_0.8"]) for r in block["by_undercall_rate"]) + " |")
    lines += [
        "",
        f"Limits, as the record states them: {power['r2_g2_power']['limits']}.",
        "",
        "## 6. Not computed anywhere",
        "",
        *[f"- {item}." for item in power["not_computed"]],
        "",
        "## 7. What the entry reporting the study has to hold (OWNER; every line blank until written)",
        "",
        "- the second rater's id, and that the second rater read `docs/RUBRIC.md` and nothing else before labelling: ____",
        "- per stage: the options in force, the three digests, the chain's state, and the report: ____",
        "- that neither rater opened a judge's label for a disagreeing frame before the consensus pass was complete: ____",
        "- who typed during the consensus pass, and who was present: ____",
        "- the verdicts, in the wording `docs/PREREG-V2.md` fixes, from `make inter-rater-v2` and not from this page: ____",
    ]
    return "\n".join(lines) + "\n"


# --- entry point ---------------------------------------------------------------------------------


def _write_or_check(root: Path, rel: str, record: dict[str, Any], check: bool) -> int:
    text = conflicts.render(record)
    path = root / rel
    if check:
        if not path.is_file() or path.read_text() != text:
            print(f"r2-adjudication: {rel} is not what this command writes now; rerun without --check", file=sys.stderr)
            return 1
        print(f"{rel} is what this command writes now")
        return 0
    path.write_text(text)
    print(f"wrote {rel}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=_ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("design", help=f"write {DESIGN_PATH}: the taxonomy and the R2-G1 design arithmetic")
    d.add_argument("--check", action="store_true")
    p = sub.add_parser("packet", help="before the consensus pass: the stage packet, the adjudication packet and the entry skeleton")
    p.add_argument("--r1", default=R1_STORE)
    p.add_argument("--r2", required=True)
    p.add_argument("--manifest", required=True, help="e.g. V2-ADJUDICATE-153")
    p.add_argument("--out", type=Path, required=True, help="a directory, not under data/labels/, that holds no packet yet")
    p.add_argument("--c1", default=None, choices=sorted(o for o in OPTIONS if o.startswith("C1")))
    p.add_argument("--c2", default=None, choices=sorted(o for o in OPTIONS if o.startswith("C2")))
    v = sub.add_parser("verify-chain", help="a stage directory against the checkout as it is now")
    v.add_argument("--dir", type=Path, required=True)
    v.add_argument("--option", action="append", default=None, choices=sorted(OPTIONS), help="an option in force; default: the adjudication packet's declaration")
    v.add_argument("--out", type=Path, default=None)
    v.add_argument("--pin-stage-packet", default=None, metavar="SHA256", help="the stage packet digest the owner's entry holds")
    v.add_argument("--pin-adjudication-packet", default=None, metavar="SHA256", help="the adjudication packet digest the owner's entry holds")
    v.add_argument("--pin-import-report", default=None, metavar="SHA256", help="the SHA-256 of import.json the owner's entry holds")
    r = sub.add_parser("dry-run", help=f"write {DRYRUN_PATH}")
    r.add_argument("--check", action="store_true")
    a = sub.add_parser("adversarial", help=f"write {ADVERSARIAL_PATH}")
    a.add_argument("--check", action="store_true")
    o = sub.add_parser("owner-packet", help=f"write {OWNER_PACKET_PATH} from the committed records")
    o.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root: Path = args.root

    out: Path | None = getattr(args, "out", None)
    if out is not None and conflicts._under_label_store(root, out):
        print(f"r2-adjudication: --out {out} is under data/labels/: only the labelling CLI and the audit export write there", file=sys.stderr)
        return 2
    if args.command == "design":
        return _write_or_check(root, DESIGN_PATH, design(root), args.check)
    if args.command == "dry-run":
        record = dry_run()
        code = _write_or_check(root, DRYRUN_PATH, record, args.check)
        return code or (1 if record["summary"]["differs"] else 0)
    if args.command == "adversarial":
        record = adversarial()
        code = _write_or_check(root, ADVERSARIAL_PATH, record, args.check)
        return code or (1 if record["summary"]["differs"] else 0)
    if args.command == "owner-packet":
        text = owner_packet(root)
        path = root / OWNER_PACKET_PATH
        if args.check:
            if not path.is_file() or path.read_text() != text:
                print(f"r2-adjudication: {OWNER_PACKET_PATH} is not what this command writes now; rerun without --check", file=sys.stderr)
                return 1
            print(f"{OWNER_PACKET_PATH} is what this command writes now")
            return 0
        path.write_text(text)
        print(f"wrote {OWNER_PACKET_PATH}")
        return 0
    if args.command == "packet":
        assert out is not None
        if any((out / name).exists() for name in (conflicts.PACKET_NAME, ADJ_PACKET_NAME)):
            print(f"r2-adjudication: {out} holds a packet; one is issued once per stage. Pick a new directory.", file=sys.stderr)
            return 2
        try:
            packet, stage_packet = build_adjudication_packet(root, args.r1, args.r2, args.manifest, [o for o in (args.c1, args.c2) if o])
        except (conflicts.PacketError, AuditLogError, ValueError) as exc:
            print(f"r2-adjudication: no packet: {exc}", file=sys.stderr)
            return 2
        for check in packet["checks"]:
            print(f"{check['status']:>6}  {check['check']}" + "".join(f"\n{'':8}{problem}" for problem in check["problems"]))
        if stage_packet is None:
            print("r2-adjudication: no packet issued; nothing was written", file=sys.stderr)
            return 1
        out.mkdir(parents=True, exist_ok=True)
        (out / conflicts.PACKET_NAME).write_text(conflicts.render(stage_packet))
        (out / conflicts.SHEET_NAME).write_text(conflicts.render_sheet(stage_packet, conflicts.seeded_order(root, conflicts.ADJUDICATION_RATER, "primary", args.manifest)))
        (out / ADJ_PACKET_NAME).write_text(conflicts.render(packet))
        (out / ENTRY_NAME).write_text(entry_skeleton(packet, stage_packet))
        print(f"wrote {out}/{{{conflicts.PACKET_NAME},{conflicts.SHEET_NAME},{ADJ_PACKET_NAME},{ENTRY_NAME}}}; adjudication packet {packet['packet_sha256']}")
        return 0
    pins = {which: value for which, value in (("stage", args.pin_stage_packet), ("adjudication", args.pin_adjudication_packet), ("report", args.pin_import_report)) if value}
    chain = verify_chain(root, args.dir, args.option, pins)
    for check in chain["checks"]:
        print(f"{check['status']:>14}  {check['check']}" + "".join(f"\n{'':16}{problem}" for problem in check["problems"]))
    print(f"state: {chain['state']}: {chain['taxonomy']['reading']}")
    for line in chain_notes(chain):
        print(f"  note: {line}")
    for option, consequence in chain["taxonomy"]["consequences"].items():
        print(f"  {option} is reversed: {consequence}")
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(conflicts.render(chain))
        print(f"wrote {out}")
    return 0 if chain["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
