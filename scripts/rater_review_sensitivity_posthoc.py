"""The direction-of-error tests under the rater's own blind review labels, and how many rater
reversals they tolerate. (D142, post hoc)

Every direction-of-error figure the paper leads with (`data/cluster_posthoc.json`
`error_direction_both_judges`, `data/net_overcall_posthoc.json`) takes the primary pass of one
rater as the truth. The project holds a second reading by the same rater of 36 of those frames:
the blind review pass of D075/D077 (`data/labels/caio/review.json`), 18 frames on which the
primary label disagreed with the open judge and 18 controls. D080 decided not to fold that pass
into any published number, and gave as its first reason that folding "can only move human gold
toward the judge". D077 had required that any use of the pass come "with the before and after";
because nothing was folded, the after was never computed. Two things follow that no committed
file answered:

1. What the direction-of-error tests read when the review label stands in for the primary label
   on the 36 reviewed frames (`review_substituted`). This is a sensitivity, not a correction:
   the review set was selected by disagreement with one judge, the rater had read the
   disagreement frames more often than the controls, and no label is changed by this script.
2. How many rater reversals each pooled test tolerates (`tipping`): the smallest number of
   over-call frames on which the rater's negative would have to be wrong for the test to stop
   clearing `alpha`, beside how many over-call frames the review pass read, how many of those it
   reversed, and how many it never read.

`review_pass` also counts each review revision as moving toward or away from each judge, which
is the claim in D080 this script checks rather than assumes.

Counts come from `cluster_posthoc._judge_error_block` and `net_overcall_posthoc.paired_cell`, so
the `primary` side of every cell is the committed figure. Reads `space/public/data/frames.json`
and the three label files; refuses to write if the rater fields of `frames.json` are not the
primary pass. Makes no network call, draws no random number, writes no other artifact.
"""

from __future__ import annotations

import copy
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from scipy.stats import binomtest, fisher_exact

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from cluster_posthoc import _FRAMES_PATH, _judge_error_block, canonicalise  # noqa: E402
from net_overcall_posthoc import ALPHA, _BATCH_CUT, paired_cell  # noqa: E402

_LABELS = _ROOT / "data" / "labels" / "caio"
_PRIMARY_PATH = _LABELS / "primary.json"
_REVIEW_PATH = _LABELS / "review.json"
_REVIEW_SET_PATH = _LABELS / "review_set.json"
_OUT_PATH = _ROOT / "data" / "rater_review_sensitivity_posthoc.json"

_TASKS = ("hand_ge1", "manipulation")
_CORPORA = ("egocentric-10k", "epic-kitchens-100", "ego4d")
_JUDGES = (("gemini-2.5-flash", "g"), ("qwen3-vl", "q"))
_ARMS = ("disagreement", "control")


def _binary(task: str, hands: int, manipulation: bool) -> bool:
    return hands >= 1 if task == "hand_ge1" else bool(manipulation)


def load() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, str]]:
    """Primary-labelled frames, review labels by frame, and each reviewed frame's arm."""
    frames = [f for f in json.loads(_FRAMES_PATH.read_text()) if f.get("r")]
    primary = {r["frame_id"]: r for r in json.loads(_PRIMARY_PATH.read_text())}
    review = {r["frame_id"]: r for r in json.loads(_REVIEW_PATH.read_text())}
    arms = {x["frame_id"]: x["arm"] for x in json.loads(_REVIEW_SET_PATH.read_text())["frames"]}
    if {f["id"] for f in frames} != set(primary):
        raise SystemExit("frames.json's rater-labelled frames are not the primary pass's frames")
    for f in frames:
        p = primary[f["id"]]
        if f["r"]["h"] != p["hands_visible"] or bool(f["r"]["m"]) != bool(p["manipulation"]):
            raise SystemExit(f"frames.json rater fields differ from primary.json for {f['id']}")
    if set(review) != set(arms) or not set(review) <= set(primary):
        raise SystemExit("review labels, the review plan and the primary pass do not line up")
    return frames, review, arms


def substitute(frames: list[dict[str, Any]], review: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """A copy of `frames` with the review label in place of the primary on reviewed frames."""
    out = copy.deepcopy(frames)
    for f in out:
        r = review.get(f["id"])
        if r is not None:
            f["r"]["h"] = r["hands_visible"]
            f["r"]["m"] = bool(r["manipulation"])
    return out


def direction_cell(block: dict[str, Any], task: str) -> dict[str, Any]:
    """The paired (McNemar) cell of D103 with D091's Fisher p-value beside it."""
    t = block[task]
    cell = paired_cell(t["over"], t["under"], block["n"])
    cell.update(
        at_risk_over=t["at_risk_over"],
        at_risk_under=t["at_risk_under"],
        fisher_p=t["fisher_p"],
    )
    return cell


def mcnemar_p(over: int, under: int) -> float:
    if over + under == 0:
        return 1.0
    return float(binomtest(over, over + under, 0.5, alternative="two-sided").pvalue)


def fisher_p(over: int, at_risk_over: int, under: int, at_risk_under: int) -> float:
    _, p = fisher_exact([[over, at_risk_over - over], [under, at_risk_under - under]])
    return float(p)


def tipping(over: int, at_risk_over: int, under: int, at_risk_under: int) -> dict[str, Any]:
    """Fewest over-call frames whose rater negative must be wrong for each test to lose `alpha`.

    Reversing the rater on an over-call frame turns it into an agreement on a rater-positive
    frame: `over` and `at_risk_over` fall by one, `at_risk_under` rises by one, `under` stays.
    Zero means the test does not clear `alpha` as the counts stand. Reversals of any other kind
    of frame (an under-call, or a frame where rater and judge agree) are not considered; the
    first can only strengthen an over-call finding, and the review pass revised no control.
    """

    def first(pvalue: Callable[[int], float]) -> int | None:
        for k in range(over + 1):
            if pvalue(k) >= ALPHA:
                return k
        return None

    k_m = first(lambda k: mcnemar_p(over - k, under))
    k_f = first(lambda k: fisher_p(over - k, at_risk_over - k, under, at_risk_under + k))
    return {
        "over": over,
        "under": under,
        "mcnemar_min_overcall_reversals_to_lose_alpha": k_m,
        "mcnemar_reversals_share_of_overcalls": None if k_m is None or over == 0 else k_m / over,
        "fisher_min_overcall_reversals_to_lose_alpha": k_f,
        "fisher_reversals_share_of_overcalls": None if k_f is None or over == 0 else k_f / over,
    }


def _direction(primary: float, review: float, judge: float) -> str:
    before, after = abs(primary - judge), abs(review - judge)
    return "toward" if after < before else "away" if after > before else "neither"


def review_pass(frames: list[dict[str, Any]], review: dict[str, dict[str, Any]], arms: dict[str, str]) -> dict[str, Any]:
    """Revisions per arm, and each one's direction relative to each judge's answer."""
    reviewed = [f for f in frames if f["id"] in review]
    views: dict[str, Any] = {
        "hand_count_ternary": lambda h, m: float(h),
        "hand_ge1": lambda h, m: float(h >= 1),
        "manipulation": lambda h, m: float(bool(m)),
    }
    out: dict[str, Any] = {
        "n_reviewed": len(reviewed),
        "n_by_arm": {a: sum(1 for f in reviewed if arms[f["id"]] == a) for a in _ARMS},
        "n_frames_revised_any_field_by_arm": {
            a: sum(
                1
                for f in reviewed
                if arms[f["id"]] == a
                and (
                    f["r"]["h"] != review[f["id"]]["hands_visible"]
                    or bool(f["r"]["m"]) != bool(review[f["id"]]["manipulation"])
                )
            )
            for a in _ARMS
        },
        "by_view": {},
    }
    for view, fn in views.items():
        revised = [
            f
            for f in reviewed
            if fn(f["r"]["h"], f["r"]["m"]) != fn(review[f["id"]]["hands_visible"], review[f["id"]]["manipulation"])
        ]
        block: dict[str, Any] = {
            "n_revised": len(revised),
            "n_revised_by_arm": {a: sum(1 for f in revised if arms[f["id"]] == a) for a in _ARMS},
            "direction_by_judge": {},
        }
        for jname, jkey in _JUDGES:
            counts = {"toward": 0, "away": 0, "neither": 0}
            for f in revised:
                r = review[f["id"]]
                counts[
                    _direction(
                        fn(f["r"]["h"], f["r"]["m"]),
                        fn(r["hands_visible"], r["manipulation"]),
                        fn(f[jkey]["h"], f[jkey]["m"]),
                    )
                ] += 1
            block["direction_by_judge"][jname] = counts
        out["by_view"][view] = block
    return out


def _coverage_of_discordant(
    frames: list[dict[str, Any]], review: dict[str, dict[str, Any]], jkey: str, task: str
) -> dict[str, int]:
    """Of the primary pass's over- and under-call frames: how many the review read and reversed."""
    over = [
        f for f in frames
        if _binary(task, f[jkey]["h"], f[jkey]["m"]) and not _binary(task, f["r"]["h"], f["r"]["m"])
    ]
    under = [
        f for f in frames
        if not _binary(task, f[jkey]["h"], f[jkey]["m"]) and _binary(task, f["r"]["h"], f["r"]["m"])
    ]

    def reversed_(f: dict[str, Any]) -> bool:
        r = review[f["id"]]
        return _binary(task, r["hands_visible"], r["manipulation"]) != _binary(task, f["r"]["h"], f["r"]["m"])

    over_read = [f for f in over if f["id"] in review]
    under_read = [f for f in under if f["id"] in review]
    return {
        "overcall_frames": len(over),
        "overcall_frames_reviewed": len(over_read),
        "overcall_frames_reversed_by_review": sum(1 for f in over_read if reversed_(f)),
        "overcall_frames_not_reviewed": len(over) - len(over_read),
        "undercall_frames": len(under),
        "undercall_frames_reviewed": len(under_read),
        "undercall_frames_reversed_by_review": sum(1 for f in under_read if reversed_(f)),
        "new_overcalls_from_review": 0,  # filled by the caller from the substituted frames
    }


def run() -> dict[str, Any]:
    frames, review, arms = load()
    subbed = substitute(frames, review)
    by_id = {f["id"]: f for f in subbed}

    def scopes(fs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        out = {"overall": fs}
        out.update({c: [f for f in fs if f["corpus"] == c] for c in _CORPORA})
        out["first_batch_93"] = [f for f in fs if f["r"]["at"] < _BATCH_CUT]
        return out

    judges: dict[str, Any] = {}
    changed: list[str] = []
    fisher_crossings: list[str] = []
    n_cells = 0
    for jname, jkey in _JUDGES:
        before_scopes, after_scopes = scopes(frames), scopes(subbed)
        jout: dict[str, Any] = {"review_substituted": {}, "tipping": {}}
        for scope in before_scopes:
            b_block = _judge_error_block(before_scopes[scope], jkey)
            a_block = _judge_error_block(after_scopes[scope], jkey)
            jout["review_substituted"][scope] = {}
            for task in _TASKS:
                b, a = direction_cell(b_block, task), direction_cell(a_block, task)
                jout["review_substituted"][scope][task] = {"primary": b, "review_substituted": a}
                if scope != "first_batch_93":  # the 16 cells D103 counts: pooled and per corpus
                    n_cells += 1
                    if b["net_overcall_significant"] != a["net_overcall_significant"]:
                        changed.append(f"{jname}.{scope}.{task}")
                    if (b["fisher_p"] < ALPHA) != (a["fisher_p"] < ALPHA):
                        fisher_crossings.append(f"{jname}.{scope}.{task}")
        for task in _TASKS:
            b = jout["review_substituted"]["overall"][task]["primary"]
            a = jout["review_substituted"]["overall"][task]["review_substituted"]
            cov = _coverage_of_discordant(frames, review, jkey, task)
            cov["new_overcalls_from_review"] = sum(
                1
                for f in frames
                if f["id"] in review
                and _binary(task, f[jkey]["h"], f[jkey]["m"])
                and _binary(task, f["r"]["h"], f["r"]["m"])
                and not _binary(task, by_id[f["id"]]["r"]["h"], by_id[f["id"]]["r"]["m"])
            )
            jout["tipping"][task] = {
                "primary": tipping(b["over"], b["at_risk_over"], b["under"], b["at_risk_under"]),
                "review_substituted": tipping(a["over"], a["at_risk_over"], a["under"], a["at_risk_under"]),
                "review_reach": cov,
            }
        judges[jname] = jout

    tips = [judges[j]["tipping"][t] for j, _ in _JUDGES for t in _TASKS]
    passed = review_pass(frames, review, arms)
    ternary = passed["by_view"]["hand_count_ternary"]["direction_by_judge"]
    summary = {
        "n_cells_overall_and_per_corpus": n_cells,
        "n_cells_net_overcall_significant_primary": sum(
            1
            for j, _ in _JUDGES
            for s in ("overall", *_CORPORA)
            for t in _TASKS
            if judges[j]["review_substituted"][s][t]["primary"]["net_overcall_significant"]
        ),
        "n_cells_net_overcall_significant_review_substituted": sum(
            1
            for j, _ in _JUDGES
            for s in ("overall", *_CORPORA)
            for t in _TASKS
            if judges[j]["review_substituted"][s][t]["review_substituted"]["net_overcall_significant"]
        ),
        "cells_where_net_overcall_reading_changes": changed,
        "cells_where_fisher_p_crosses_alpha": fisher_crossings,
        "min_mcnemar_reversals_to_lose_alpha_among_significant_pooled_cells": min(
            (
                t["primary"]["mcnemar_min_overcall_reversals_to_lose_alpha"]
                for t in tips
                if t["primary"]["mcnemar_min_overcall_reversals_to_lose_alpha"]
            ),
            default=None,
        ),
        "min_fisher_reversals_to_lose_alpha_pooled": min(
            (
                t["primary"]["fisher_min_overcall_reversals_to_lose_alpha"]
                for t in tips
                if t["primary"]["fisher_min_overcall_reversals_to_lose_alpha"] is not None
            ),
            default=None,
        ),
        "max_overcall_frames_not_reviewed_share": max(
            t["review_reach"]["overcall_frames_not_reviewed"] / t["review_reach"]["overcall_frames"] for t in tips
        ),
        "n_binary_revisions_away_from_a_judge": sum(
            passed["by_view"][v]["direction_by_judge"][j]["away"] for v in _TASKS for j, _ in _JUDGES
        ),
        "n_ternary_hand_revisions_away_from_open_judge": ternary["qwen3-vl"]["away"],
        "n_ternary_hand_revisions_away_from_vendor_labels": ternary["gemini-2.5-flash"]["away"],
        "n_new_overcalls_from_review": {
            j: {t: judges[j]["tipping"][t]["review_reach"]["new_overcalls_from_review"] for t in _TASKS}
            for j, _ in _JUDGES
        },
    }
    payload = {
        "decision": "D142",
        "status": "post_hoc",
        "alpha": ALPHA,
        "multiplicity": "none applied; every p-value is raw",
        "tests": {
            "mcnemar": "exact two-sided McNemar (binomial on discordant pairs, p0 = 0.5), as D103",
            "fisher": "Fisher's exact test of over-call rate against under-call rate, as D091",
        },
        "what_is_substituted": (
            "the blind review pass's label in place of the primary label on the reviewed frames; "
            "a sensitivity only: D080 stands, no label and no published figure is changed"
        ),
        "n_primary": len(frames),
        "review_pass": passed,
        "judges": judges,
        "summary": summary,
    }
    out: dict[str, Any] = canonicalise(payload)
    return out


def render(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, allow_nan=False) + "\n"


def main() -> int:
    _OUT_PATH.write_text(render(run()))
    print(f"wrote {_OUT_PATH.relative_to(_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
