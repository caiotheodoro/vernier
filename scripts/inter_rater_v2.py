"""Every quantity `docs/PREREG-V2.md` registers, in one run.

    python3 scripts/inter_rater_v2.py --r1 caio --r2 <rater> --out data/inter_rater_v2.json

Reads only committed files and the two raters' label stores. Calls no judge. `docs/PREREG-V2.md`
is the specification; this module implements it and adds nothing to it. Where that file and a
shorter description of this script disagree, that file wins.

Order of work, which the registration fixes:

1. **R2-G1**, the two raters against each other. Computed first, and computed only once `R2`
   has labelled every frame of `V2-R2-153`. It is what identifies the disagreeing frames, which
   are written out as a manifest of frame identities for the adjudication pass. Until R2-G1 is
   evaluated the two raters' answers are not compared at all: the report names no frame, counts
   no difference and no manifest is written, so a run in the middle of a pass tells whoever ran
   it how many frames each rater has labelled and nothing about what they answered (D144, which
   closes conflict C3 of `docs/R2-RUNBOOK.md`). Adjudication is per manifest, so the same holds
   for `V2-EXTRA-117` until both raters have finished it.
2. **Adjudication** happens outside this script, through the labelling CLI with rater id
   `adjudication`. The registration puts it before any judge-against-human number on those
   frames, against any reference. So while adjudication is incomplete this script stops after
   R2-G1 and reports R2-G2 and M-V2 as withheld. `--adjudication-skipped` is the explicit
   statement that adjudication will not be carried out; only then are the `R2`-alone and
   `R1`-alone results computed, with every consensus quantity reported as not evaluated.
3. **R2-G2**, both judges' error direction against `R2` alone and against consensus gold, with
   the exact-agreement subset as a third, descriptive table.
4. **M-V2**, only if both raters labelled all of `V2-EXTRA-117`; otherwise *not run*.

Nothing here is a model's opinion: every verdict is a threshold applied by code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from statistics import median
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import margin_analysis  # noqa: E402
from cluster_posthoc import (  # noqa: E402
    _EPIC_ICC_GRID,
    _EPIC_PARTICIPANTS,
    _TASK_TO_H2,
    _judge_error_block,
    expected_m_tilde,
)
from wave4_analysis import agreement_from_pairs, at_least_one_hand  # noqa: E402

from vernier.estimation.ppi import estimate_prevalence  # noqa: E402
from vernier.labels.store import HumanLabelStore  # noqa: E402
from vernier.models import FrameRef, HumanLabel  # noqa: E402

PREREG_PATH = _ROOT / "docs" / "PREREG-V2.md"
PREREG_SHA_PATH = _ROOT / "docs" / "PREREG-V2.md.sha256"
MANIFEST_153 = _ROOT / "data" / "membership" / "V2-R2-153.json"
MANIFEST_117 = _ROOT / "data" / "membership" / "V2-EXTRA-117.json"
_FRAMES_PATH = _ROOT / "space" / "public" / "data" / "frames.json"
_CLUSTER_POSTHOC_PATH = _ROOT / "data" / "cluster_posthoc.json"
_LABEL_ROOT = _ROOT / "data" / "labels"

ADJUDICATION_RATER = "adjudication"
GATE_AC1 = 0.70
GATE_CODINGS = ("hand_count", "manipulation")
BATCH_1_N = 93
FISHER_ALPHA = 0.05
RETEST_MIN_DAYS = 7.0
M_V2_ARMS = ("G200-ego", "G200-epic")
SAMPLES = ("G200-ego", "G200-epic", "G200-ego4d")
JUDGES = (("gemini-2.5-flash", "g"), ("qwen3-vl", "q"))
# The two tasks R2-G2 gives a verdict on, by `_judge_error_block`'s own keys.
VERDICT_TASKS = ("manipulation", "hand_ge1")
_CODING_CATEGORIES: dict[str, tuple[object, ...]] = {
    "hand_count": (0, 1, 2),
    "hand_ge1": (False, True),
    "manipulation": (False, True),
}
_BATCH_CONFOUND = (
    "Batch 2 has no G200-ego4d frames, so the batches differ in corpus mix as well as in "
    "pace. Descriptive; no threshold is attached."
)
_WHY_NOT_CLUSTERED = margin_analysis._WHY_NOT_CLUSTERED


# ── inputs ───────────────────────────────────────────────────────────────────────────────


def load_manifest(path: Path) -> list[FrameRef]:
    return [FrameRef.model_validate(r) for r in json.loads(path.read_text())]


def load_primary(rater: str, label_root: Path) -> list[HumanLabel]:
    """A rater's primary pass in file order, or an empty list if the rater has no store."""
    store_dir = label_root / rater
    if not (store_dir / "primary.json").is_file():
        return []
    return HumanLabelStore(store_dir).read_pass("primary")


def _by_frame(labels: list[HumanLabel], frame_ids: set[str]) -> dict[str, HumanLabel]:
    return {lab.frame_id: lab for lab in labels if lab.frame_id in frame_ids}


def _coding_value(label: HumanLabel, coding: str) -> object:
    if coding == "hand_count":
        return label.hands_visible
    if coding == "hand_ge1":
        return at_least_one_hand(label.hands_visible)
    if coding == "manipulation":
        return label.manipulation
    raise ValueError(f"unknown coding {coding!r}")


# ── R2-G1 ────────────────────────────────────────────────────────────────────────────────


def agreement_table(
    r1: dict[str, HumanLabel], r2: dict[str, HumanLabel], frame_ids: list[str]
) -> dict[str, Any]:
    """AC1 with its interval, kappa and raw agreement on the three codings, over `frame_ids`."""
    if not frame_ids:
        return {"n": 0, "why_absent": "no frame in this subset"}
    out: dict[str, Any] = {"n": len(frame_ids)}
    for coding, categories in _CODING_CATEGORIES.items():
        pairs: list[tuple[object, object]] = [
            (_coding_value(r1[fid], coding), _coding_value(r2[fid], coding)) for fid in frame_ids
        ]
        out[coding] = agreement_from_pairs(pairs, categories)
    return out


def split_batches(r1_primary: list[HumanLabel], manifest_ids: set[str]) -> tuple[list[str], list[str]]:
    """Batch 1: the first 93 records of R1's primary pass in file order. Batch 2: the rest of
    the manifest. Later records (the extension) belong to neither."""
    batch_1 = [lab.frame_id for lab in r1_primary[:BATCH_1_N]]
    if not set(batch_1) <= manifest_ids:
        raise ValueError("R1's first 93 primary records are not all in the R2 manifest")
    in_batch_1 = set(batch_1)
    batch_2 = [lab.frame_id for lab in r1_primary[BATCH_1_N:] if lab.frame_id in manifest_ids]
    if in_batch_1 & set(batch_2) or len(batch_1) + len(batch_2) != len(manifest_ids):
        raise ValueError("Batch 1 and Batch 2 do not partition the R2 manifest")
    return batch_1, batch_2


def r2_g1(
    r1_primary: list[HumanLabel], r2_primary: list[HumanLabel], manifest: list[FrameRef]
) -> dict[str, Any]:
    ids = {f.frame_id for f in manifest}
    r1, r2 = _by_frame(r1_primary, ids), _by_frame(r2_primary, ids)
    counts = {"n_manifest": len(ids), "n_r1": len(r1), "n_r2": len(r2)}
    if len(r1) != len(ids) or len(r2) != len(ids):
        return {
            "status": "not_evaluated",
            "why": "R2-G1 is defined over all frames of the manifest; a rater has not finished it",
            **counts,
        }
    ordered = sorted(ids)
    sample_of = {f.frame_id: f.sample for f in manifest}
    overall = agreement_table(r1, r2, ordered)
    batch_1, batch_2 = split_batches(r1_primary, ids)
    tables = {"batch_1": agreement_table(r1, r2, batch_1), "batch_2": agreement_table(r1, r2, batch_2)}
    gate_tasks = {}
    for coding in GATE_CODINGS:
        cell = overall[coding]
        passed = cell["ac1"] >= GATE_AC1
        gate_tasks[coding] = {
            "ac1": cell["ac1"],
            "ac1_ci": cell["ac1_ci"],
            "passed": passed,
            "interval_excludes_failure": cell["ac1_ci"]["lo"] >= GATE_AC1,
            "flagged_rubric_ambiguity": not passed,
        }
    passed_all = all(t["passed"] for t in gate_tasks.values())
    return {
        "status": "evaluated",
        **counts,
        "overall": overall,
        "per_corpus": {
            s: agreement_table(r1, r2, [fid for fid in ordered if sample_of[fid] == s]) for s in SAMPLES
        },
        "batches": {
            **tables,
            "ac1_batch_2_minus_batch_1": {
                c: tables["batch_2"][c]["ac1"] - tables["batch_1"][c]["ac1"] for c in _CODING_CATEGORIES
            },
            "note": _BATCH_CONFOUND,
        },
        "gate": {"threshold_ac1": GATE_AC1, "codings": list(GATE_CODINGS), "tasks": gate_tasks},
        "decidability_gate_passed": passed_all,
    }


# ── consensus gold ───────────────────────────────────────────────────────────────────────

IDENTIFIED = "identified"
WITHHELD_UNTIL_COMPLETE = "withheld_until_both_raters_finish_the_manifest"
WITHHELD_UNTIL_G1 = "withheld_until_R2_G1_is_evaluated"


def identification(
    r1: dict[str, HumanLabel],
    r2: dict[str, HumanLabel],
    manifests: dict[str, list[FrameRef]],
    *,
    g1_evaluated: bool,
) -> dict[str, Any]:
    """Which frames go to adjudication, per manifest, and only when the registration allows it.

    `docs/PREREG-V2.md`: "Adjudication is per manifest. For the frames of a manifest it happens
    after both raters have finished that manifest", and R2-G1 "is computed first; it is what
    identifies the disagreeing frames". So a manifest's disagreeing frames are identified only
    when R2-G1 has been evaluated and both raters have labelled every frame of that manifest.
    Before that the two raters' answers on it are not compared: the block below then depends on
    how many frames each rater has labelled and on nothing either of them answered, which
    `tests/test_inter_rater_v2_blinding.py` holds it to.
    """
    out: dict[str, Any] = {"identification": {}}
    for stem, frames in manifests.items():
        ids = {f.frame_id for f in frames}
        counts = {"n_manifest": len(ids), "n_r1": len(ids & set(r1)), "n_r2": len(ids & set(r2))}
        if not g1_evaluated:
            status = WITHHELD_UNTIL_G1
        elif counts["n_r1"] != len(ids) or counts["n_r2"] != len(ids):
            status = WITHHELD_UNTIL_COMPLETE
        else:
            status = IDENTIFIED
        out["identification"][stem] = {"status": status, **counts}
        out[stem] = (
            disagreeing_frames({f: r1[f] for f in ids}, {f: r2[f] for f in ids}) if status == IDENTIFIED else []
        )
    return out



def disagreeing_frames(r1: dict[str, HumanLabel], r2: dict[str, HumanLabel]) -> list[str]:
    """Frames both raters labelled that differ on ternary hand count or on manipulation."""
    return sorted(
        fid
        for fid in set(r1) & set(r2)
        if r1[fid].hands_visible != r2[fid].hands_visible or r1[fid].manipulation != r2[fid].manipulation
    )


def consensus_gold(
    r1: dict[str, HumanLabel],
    r2: dict[str, HumanLabel],
    adjudicated: dict[str, HumanLabel],
    frame_ids: list[str],
) -> tuple[dict[str, HumanLabel] | None, dict[str, Any]]:
    """The agreed value where the raters agree, the adjudicated record where they do not.

    Returns `(None, info)` when any disagreeing frame has no adjudicated record: consensus is
    all or nothing over `frame_ids`, never a partial set with the hard frames missing.
    """
    disagree = set(disagreeing_frames({f: r1[f] for f in frame_ids}, {f: r2[f] for f in frame_ids}))
    missing = sorted(disagree - set(adjudicated))
    info: dict[str, Any] = {
        "n": len(frame_ids),
        "n_agree": len(frame_ids) - len(disagree),
        "n_disagree": len(disagree),
        "n_adjudicated": len(disagree) - len(missing),
    }
    if missing:
        info.update(status="not_evaluated", why=f"{len(missing)} disagreeing frames have no adjudicated record")
        return None, info
    info["status"] = "evaluated"
    return {fid: (adjudicated[fid] if fid in disagree else r1[fid]) for fid in frame_ids}, info


def exact_agreement_subset(r1: dict[str, HumanLabel], r2: dict[str, HumanLabel], frame_ids: list[str]) -> dict[str, HumanLabel]:
    disagree = set(disagreeing_frames({f: r1[f] for f in frame_ids}, {f: r2[f] for f in frame_ids}))
    return {fid: r1[fid] for fid in frame_ids if fid not in disagree}


# ── R2-G2 ────────────────────────────────────────────────────────────────────────────────


def _replicated(cell: dict[str, Any]) -> dict[str, Any]:
    """*Replicated*: over-call rate exceeds under-call rate and Fisher exact p < 0.05."""
    over = cell["over"] / cell["at_risk_over"] if cell["at_risk_over"] else None
    under = cell["under"] / cell["at_risk_under"] if cell["at_risk_under"] else None
    ok = over is not None and under is not None and over > under and cell["fisher_p"] < FISHER_ALPHA
    return {
        "over_rate": over,
        "under_rate": under,
        "fisher_p": cell["fisher_p"],
        "verdict": "replicated" if ok else "not_replicated",
    }


def error_direction(reference: dict[str, HumanLabel], frames: dict[str, dict[str, Any]], *, verdicts: bool) -> dict[str, Any]:
    """`scripts/cluster_posthoc.py::_judge_error_block`, with the human reference swapped in."""
    rows = [
        {**frames[fid], "r": {"h": lab.hands_visible, "m": lab.manipulation}}
        for fid, lab in sorted(reference.items())
    ]
    out: dict[str, Any] = {"n": len(rows), "judges": {}}
    for judge, key in JUDGES:
        overall = _judge_error_block(rows, key)
        block: dict[str, Any] = {
            "overall": overall,
            "per_corpus": {
                corpus: _judge_error_block([r for r in rows if r["corpus"] == corpus], key)
                for corpus in ("egocentric-10k", "epic-kitchens-100", "ego4d")
            },
        }
        if verdicts:
            block["verdicts"] = {task: _replicated(overall[task]) for task in VERDICT_TASKS}
        epic = block["per_corpus"]["epic-kitchens-100"]["manipulation"]
        block["epic_kitchens_manipulation_cell"] = {
            **epic,
            "under_calls_exceed_over_calls": _replicated(epic)["under_rate"] is not None
            and _replicated(epic)["over_rate"] is not None
            and _replicated(epic)["under_rate"] > _replicated(epic)["over_rate"],
        }
        out["judges"][judge] = block
    return out


def upper_bound_framing(gate_passed: bool, against_r2: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for task in VERDICT_TASKS:
        replicated = {j: against_r2["judges"][j]["verdicts"][task]["verdict"] == "replicated" for j, _ in JUDGES}
        out[task] = {
            "r2_g1_passed": gate_passed,
            "replicated_against_r2_alone": replicated,
            "permitted": gate_passed and all(replicated.values()),
        }
    return out


# ── M-V2 ─────────────────────────────────────────────────────────────────────────────────


def cluster_parameters(posthoc: dict[str, Any], task: str) -> dict[str, float]:
    """The raw-corpus quantities Models 1 and 2 scale by. They are measured on S10k-U/S10k-S
    and do not depend on the gold sample, so they are read; the intervals are recomputed."""
    raw = posthoc["raw_corpus_clustering"]
    key = _TASK_TO_H2[task]
    u, s = raw["S10k-U"]["tasks"], raw["S10k-S"]["tasks"]
    return {
        "ego_sum_p_sq": float(u["active_manipulation"]["worker_anova"]["sum_p_sq"]),
        "rho_ego": float(u[key]["worker_anova"]["icc"]),
        "deff_max": max(float(u[key]["worker_deff"]), float(s[key]["worker_deff"])),
    }


def decision(lo_pp: float, hi_pp: float, published_pp: float) -> dict[str, bool]:
    """The registered rule on a two-sided 95% interval `[L, U]` for Δ_manip, in pp."""
    return {
        "published_margin_excluded": hi_pp < published_pp,
        "lead_confirmed": lo_pp > 0,
        "unresolved": lo_pp <= 0 and hi_pp >= published_pp,
    }


def margin_intervals(
    gold_by_arm: dict[str, list[HumanLabel]], task: str, params: dict[str, float]
) -> dict[str, Any]:
    """Δ = θ̂_ego − θ̂_epic with the vendor's stored labels as the model arm, under the iid
    PPI++ interval, Model 1 (three participant-ICC scenarios) and Model 2, at this gold size."""
    ego_s, epic_s = M_V2_ARMS
    blocks: dict[str, Any] = {}
    comps: dict[str, tuple[float, float, int, int]] = {}
    for sample in M_V2_ARMS:
        gold = gold_by_arm[sample]
        pool = margin_analysis._vendor_full_arm(sample, gold)  # type: ignore[arg-type]
        blocks[sample] = estimate_prevalence(
            corpus=margin_analysis._CORPUS_NAME[sample],
            task=task,
            prompt_variant="P0b",
            judge="gemini-2.5-flash",
            gold=gold,
            judged=pool,
            published=margin_analysis._PUBLISHED[sample][task],
            cluster_by=None,
            why_not_clustered=_WHY_NOT_CLUSTERED,
        ).ppi
        comps[sample] = margin_analysis._variance_components(gold, pool, task)
    registered = margin_analysis.margin(
        blocks[ego_s],
        blocks[epic_s],
        margin_analysis._PUBLISHED[ego_s][task],
        margin_analysis._PUBLISHED[epic_s][task],
    )
    point = registered["corrected_margin_pp"] / 100.0
    z = margin_analysis._Z
    v_res_ego, v_unl_ego, n_ego, big_n_ego = comps[ego_s]
    v_res_epic, v_unl_epic, n_epic, big_n_epic = comps[epic_s]
    rho_ego = max(0.0, params["rho_ego"])

    def _ci(var: float) -> dict[str, float]:
        se = math.sqrt(var)
        return {"lo": (point - z * se) * 100, "hi": (point + z * se) * 100, "se_pp": se * 100}

    deff_ego_gold = 1.0 + (expected_m_tilde(n_ego, params["ego_sum_p_sq"]) - 1.0) * rho_ego
    deff_ego_unl = 1.0 + (expected_m_tilde(big_n_ego, params["ego_sum_p_sq"]) - 1.0) * rho_ego
    var_ego_m1 = deff_ego_gold * v_res_ego / n_ego + deff_ego_unl * v_unl_ego
    epic_p_sq = 1.0 / _EPIC_PARTICIPANTS
    intervals: dict[str, dict[str, float]] = {
        "iid_ppi": {"lo": registered["ci_pp"]["lo"], "hi": registered["ci_pp"]["hi"], "se_pp": registered["se_pp"]}
    }
    for name, rho_epic in (
        ("model1_low_0.02", _EPIC_ICC_GRID[0]),
        ("model1_matched_ego_anova", rho_ego),
        ("model1_high_0.10", _EPIC_ICC_GRID[1]),
    ):
        # The EPIC gold cluster factor is taken at this run's n, not frozen at an earlier one.
        deff_epic_gold = 1.0 + (expected_m_tilde(n_epic, epic_p_sq) - 1.0) * rho_epic
        deff_epic_unl = 1.0 + (expected_m_tilde(big_n_epic, epic_p_sq) - 1.0) * rho_epic
        intervals[name] = _ci(var_ego_m1 + deff_epic_gold * v_res_epic / n_epic + deff_epic_unl * v_unl_epic)
    var_iid = v_res_ego / n_ego + v_unl_ego + v_res_epic / n_epic + v_unl_epic
    intervals["model2_direct_deff"] = _ci(params["deff_max"] * var_iid)
    return {
        "delta_pp": point * 100,
        "published_margin_pp": registered["published_margin_pp"],
        "theta_ego": blocks[ego_s].model_dump(mode="json"),
        "theta_epic": blocks[epic_s].model_dump(mode="json"),
        "n_gold": {ego_s: n_ego, epic_s: n_epic},
        "cluster_parameters": params,
        "intervals_pp": intervals,
    }


def manipulation_verdict(result: dict[str, Any]) -> dict[str, Any]:
    """The sentence the write-up may use is the one that holds under the iid interval; it is
    robust to clustering only if it also holds under every Model 1 and Model 2 interval."""
    pub = result["published_margin_pp"]
    per = {name: decision(ci["lo"], ci["hi"], pub) for name, ci in result["intervals_pp"].items()}
    registered = per["iid_ppi"]
    robust = {
        verdict: all(d[verdict] for d in per.values())
        for verdict in ("published_margin_excluded", "lead_confirmed")
        if registered[verdict]
    }
    return {"registered": registered, "per_interval": per, "robust_to_clustering": robust}


def m_v2(
    r1: dict[str, HumanLabel],
    r2: dict[str, HumanLabel],
    adjudicated: dict[str, HumanLabel],
    manifests: list[FrameRef],
    extension: list[FrameRef],
    posthoc: dict[str, Any],
    *,
    adjudication_skipped: bool,
) -> dict[str, Any]:
    ext_ids = {f.frame_id for f in extension}
    reached = {"n_extension": len(ext_ids), "n_r1": len(ext_ids & set(r1)), "n_r2": len(ext_ids & set(r2))}
    if reached["n_r1"] != len(ext_ids) or reached["n_r2"] != len(ext_ids):
        return {
            "status": "not_run",
            "why": "both raters must label every extension frame; the margin stays exploratory",
            **reached,
        }
    arm_ids = {s: sorted(f.frame_id for f in manifests if f.sample == s) for s in M_V2_ARMS}
    all_ids = [fid for s in M_V2_ARMS for fid in arm_ids[s]]
    consensus, info = consensus_gold(r1, r2, adjudicated, all_ids)
    if consensus is None and not adjudication_skipped:
        return {"status": "withheld_pending_adjudication", "consensus": info, **reached}
    golds: dict[str, dict[str, HumanLabel] | None] = {"consensus": consensus, "r2_alone": r2, "r1_alone": r1}
    out: dict[str, Any] = {"status": "evaluated", "consensus": info, **reached, "gold": {}}
    for name, gold in golds.items():
        if gold is None:
            out["gold"][name] = {"status": "not_evaluated", "why": info["why"]}
            continue
        by_arm = {s: [gold[fid] for fid in arm_ids[s]] for s in M_V2_ARMS}
        primary = margin_intervals(by_arm, "manipulation", cluster_parameters(posthoc, "manipulation"))
        primary["verdict"] = manipulation_verdict(primary)
        secondary = margin_intervals(by_arm, "hand_count", cluster_parameters(posthoc, "hand_count"))
        secondary["verdict"] = None
        out["gold"][name] = {"status": "evaluated", "delta_manip": primary, "delta_ge1h": secondary}
    out["registered_gold"] = "consensus"
    out["registered_verdict"] = (
        out["gold"]["consensus"]["delta_manip"]["verdict"] if consensus is not None else None
    )
    return out


# ── optional retest ──────────────────────────────────────────────────────────────────────


def enforced_gap_retest(rater: str, label_root: Path, manifest_ids: set[str]) -> dict[str, Any]:
    """Intra-rater agreement on retest labels written at least seven days after the primary."""
    store_dir = label_root / rater
    if not (store_dir / "retest.json").is_file():
        return {"status": "not_run", "n_pairs": 0}
    store = HumanLabelStore(store_dir)
    primary = _by_frame(store.read_pass("primary"), manifest_ids)
    pairs: list[tuple[HumanLabel, HumanLabel]] = []
    gaps: list[float] = []
    for lab in store.read_pass("retest"):
        first = primary.get(lab.frame_id)
        if first is None:
            continue
        gap = (lab.labelled_at - first.labelled_at).total_seconds() / 86_400.0
        if gap >= RETEST_MIN_DAYS:
            pairs.append((first, lab))
            gaps.append(gap)
    if not pairs:
        return {"status": "not_run", "n_pairs": 0, "min_separation_days": RETEST_MIN_DAYS}
    out: dict[str, Any] = {"status": "evaluated", "n_pairs": len(pairs), "median_gap_days": median(gaps)}
    for coding, categories in _CODING_CATEGORIES.items():
        out[coding] = agreement_from_pairs(
            [(_coding_value(a, coding), _coding_value(b, coding)) for a, b in pairs], categories
        )
    return out


# ── assembly ─────────────────────────────────────────────────────────────────────────────


def analyse(
    *,
    r1_primary: list[HumanLabel],
    r2_primary: list[HumanLabel],
    adjudication: list[HumanLabel],
    manifest_153: list[FrameRef],
    manifest_117: list[FrameRef],
    frames: dict[str, dict[str, Any]],
    posthoc: dict[str, Any],
    adjudication_skipped: bool = False,
) -> dict[str, Any]:
    """Pure: labels and committed inputs in, the report body out. No file is read or written."""
    ids_153 = {f.frame_id for f in manifest_153}
    all_frames = manifest_153 + manifest_117
    all_ids = {f.frame_id for f in all_frames}
    r1, r2 = _by_frame(r1_primary, all_ids), _by_frame(r2_primary, all_ids)
    adjudicated = _by_frame(adjudication, all_ids)
    out: dict[str, Any] = {
        "adjudication_skipped": adjudication_skipped,
        "n_labels_outside_manifests": {
            "r1": sum(1 for lab in r1_primary if lab.frame_id not in all_ids),
            "r2": sum(1 for lab in r2_primary if lab.frame_id not in all_ids),
        },
    }
    g1 = r2_g1(r1_primary, r2_primary, manifest_153)
    out["R2_G1"] = g1
    # Nothing below compares the two raters' answers on a manifest one of them has not finished
    # (D144). The first stage is R2-G1's own condition; the extension has the same one.
    found = identification(
        r1,
        r2,
        {"V2-R2-153": manifest_153, "V2-EXTRA-117": manifest_117},
        g1_evaluated=g1["status"] == "evaluated",
    )
    if all(block["status"] == IDENTIFIED for block in found["identification"].values()):
        g1["all_dual_labelled_descriptive"] = agreement_table(r1, r2, sorted(all_ids))
    out["disagreements"] = {
        **found,
        "n_awaiting_adjudication": sum(
            1 for stem in ("V2-R2-153", "V2-EXTRA-117") for fid in found[stem] if fid not in adjudicated
        ),
    }
    if g1["status"] != "evaluated":
        why = {"status": "not_evaluated", "why": "R2-G1 has not been evaluated"}
        out["R2_G2"], out["M_V2"] = why, {**why, "status": "not_run"}
        return out

    ordered_153 = sorted(ids_153)
    consensus, info = consensus_gold(r1, r2, adjudicated, ordered_153)
    if consensus is None and not adjudication_skipped:
        out["R2_G2"] = {"status": "withheld_pending_adjudication", "consensus": info}
    else:
        against_r2 = error_direction({f: r2[f] for f in ordered_153}, frames, verdicts=True)
        out["R2_G2"] = {
            "status": "evaluated",
            "rests_on_gold_that_failed_decidability_gate": not g1["decidability_gate_passed"],
            "consensus": info,
            "against_r2_alone": against_r2,
            "against_consensus": (
                error_direction(consensus, frames, verdicts=True)
                if consensus is not None
                else {"status": "not_evaluated", "why": info["why"]}
            ),
            "exact_agreement_subset_descriptive": {
                **error_direction(exact_agreement_subset(r1, r2, ordered_153), frames, verdicts=False),
                "note": "Not consensus gold: dropping disagreements removes the hard frames and biases a judge's error rate downward.",
            },
            "upper_bound_framing": upper_bound_framing(g1["decidability_gate_passed"], against_r2),
        }
    out["M_V2"] = m_v2(
        r1, r2, adjudicated, all_frames, manifest_117, posthoc, adjudication_skipped=adjudication_skipped
    )
    if out["M_V2"]["status"] == "evaluated":
        out["M_V2"]["rests_on_gold_that_failed_decidability_gate"] = not g1["decidability_gate_passed"]
    return out


def adjudication_manifest_path(stem: str, out_dir: Path) -> Path:
    return out_dir / f"V2-ADJUDICATE-{stem.split('-')[-1]}.json"


def write_disagreement_manifests(report: dict[str, Any], manifests: dict[str, list[FrameRef]], out_dir: Path) -> list[str]:
    """Frame identity only, one file per source manifest, for the adjudication pass.

    A manifest whose disagreeing frames are not identified yet is never written, whatever the
    report's lists hold: the status is read here as well, so a caller cannot write one early.
    """
    written: list[str] = []
    for stem, frames in manifests.items():
        if report["disagreements"]["identification"][stem]["status"] != IDENTIFIED:
            continue
        wanted = set(report["disagreements"][stem])
        if not wanted:
            continue
        path = adjudication_manifest_path(stem, out_dir)
        records = [f.model_dump(mode="json") for f in sorted(frames, key=lambda f: f.frame_id) if f.frame_id in wanted]
        path.write_text(json.dumps(records, indent=2) + "\n")
        written.append(str(path))
    return written


def premature_adjudication_manifests(report: dict[str, Any], out_dir: Path) -> list[str]:
    """Adjudication manifests on disk for a source manifest whose frames are not identified.

    No run of this script writes one in that state, so such a file is left over from a run of
    the script as it was before D144, or was put there by hand. It is not the adjudication
    manifest: the run after the pass is complete writes a different one over it, and a consensus
    session begun on the first is refused on the second. It is reported and the run fails; it
    is not deleted, since this script does not remove files under `data/membership/`.
    """
    return sorted(
        str(adjudication_manifest_path(stem, out_dir))
        for stem, block in report["disagreements"]["identification"].items()
        if block["status"] != IDENTIFIED and adjudication_manifest_path(stem, out_dir).exists()
    )


def _check_prereg() -> str:
    digest = hashlib.sha256(PREREG_PATH.read_bytes()).hexdigest()
    if digest != PREREG_SHA_PATH.read_text().split()[0]:
        raise SystemExit(f"{PREREG_PATH} does not match {PREREG_SHA_PATH}; refusing to analyse")
    return digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--r1", required=True)
    parser.add_argument("--r2", required=True)
    parser.add_argument("--out", type=Path, default=_ROOT / "data" / "inter_rater_v2.json")
    parser.add_argument("--label-root", type=Path, default=_LABEL_ROOT)
    parser.add_argument("--disagreement-manifest-dir", type=Path, default=MANIFEST_153.parent)
    parser.add_argument(
        "--adjudication-skipped",
        action="store_true",
        help="state that adjudication will not be carried out: single-rater results are "
        "computed and every consensus quantity is reported as not evaluated",
    )
    args = parser.parse_args(argv)
    if args.r1 == args.r2 or ADJUDICATION_RATER in (args.r1, args.r2):
        parser.error("--r1 and --r2 must be two different raters, neither named 'adjudication'")

    manifest_153, manifest_117 = load_manifest(MANIFEST_153), load_manifest(MANIFEST_117)
    report: dict[str, Any] = {
        "prereg": "docs/PREREG-V2.md",
        "prereg_sha256": _check_prereg(),
        "raters": {"r1": args.r1, "r2": args.r2, "adjudication": ADJUDICATION_RATER},
        **analyse(
            r1_primary=load_primary(args.r1, args.label_root),
            r2_primary=load_primary(args.r2, args.label_root),
            adjudication=load_primary(ADJUDICATION_RATER, args.label_root),
            manifest_153=manifest_153,
            manifest_117=manifest_117,
            frames={f["id"]: f for f in json.loads(_FRAMES_PATH.read_text())},
            posthoc=json.loads(_CLUSTER_POSTHOC_PATH.read_text()),
            adjudication_skipped=args.adjudication_skipped,
        ),
    }
    ids_153 = {f.frame_id for f in manifest_153}
    report["optional_retest"] = {
        rater: enforced_gap_retest(rater, args.label_root, ids_153) for rater in (args.r1, args.r2)
    }
    report["disagreement_manifests_written"] = (
        write_disagreement_manifests(
            report, {"V2-R2-153": manifest_153, "V2-EXTRA-117": manifest_117}, args.disagreement_manifest_dir
        )
        if report["disagreements"]["n_awaiting_adjudication"]
        else []
    )
    premature = premature_adjudication_manifests(report, args.disagreement_manifest_dir)
    report["premature_adjudication_manifests"] = premature
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    for key in ("R2_G1", "R2_G2", "M_V2"):
        print(f"{key}: {report[key]['status']}")
    for stem, block in report["disagreements"]["identification"].items():
        print(f"disagreeing frames of {stem}: {block['status']}")
    print(f"wrote {args.out}")
    if premature:
        print(
            "an adjudication manifest exists for a manifest whose disagreeing frames are not identified yet: "
            + ", ".join(premature)
            + ". It was not written by this run and is not the adjudication manifest. Do not open it or start "
            "a consensus session on it; record it in the session notes and remove it (docs/R2-RUNBOOK.md).",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
