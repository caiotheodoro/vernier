"""How far the two judge arms are two opinions: judge-judge agreement and error dependence.
(D158, post hoc)

`docs/PRE-REGISTRATION.md` ("Statistics, chosen now", row "Judge-judge agreement") registers
"pairwise AC1 and kappa ... plus an explicit judge-error-dependence estimate, because a panel
whose errors correlate buys less than three independent opinions". The unit exists
(`vernier.agreement.dependence.judge_error_dependence`) and is tested. Until this script no
committed result file held either quantity for the panel as it ran (D042: the vendor's stored
`gemini-2.5-flash` labels and the live open judge), and the paper called the open judge
"independent" while reporting its direction-of-error counts beside the vendor's as though they
were a second sample. They are not: both judges are scored on the same frames against the same
single rater, and some of their over-call frames are the same frames.

What is written, all from `space/public/data/frames.json` and the label files, with no random
number and no network call:

1. `judge_judge_agreement`: raw agreement, Gwet's AC1 and Cohen's kappa between the two judges on
   the three 200-frame gold pools (no human label is needed for this) and on the primary-labelled
   frames, per task.
2. `error_dependence`: per binary task, the 2x2 table of the two judges' errors against the
   primary label, its phi coefficient (the registered unit's statistic, which the unit computes
   on manipulation only), and the same table inside each rater stratum. The stratified tables
   matter because an over-call can only happen on a rater-negative frame: part of the pooled phi
   is that restriction and not a property of the judges. The count of frames behind the two
   judges' over-calls (sum, distinct, shared) is beside it.
3. `exact tests`: under independence of the two judges given the rater's label (and, in the
   stratified version, the corpus), the shared count in a stratum is hypergeometric given both
   judges' counts in it. The one-sided p-value is the probability of at least the observed
   number of shared frames, summed exactly over strata by convolution in rational arithmetic.
4. `review_by_overcall_cell`: of the frames only the vendor, only the open judge, or both
   over-called, how many the rater's blind review pass (D075/D077) read and how many it
   reversed. The review set was chosen by disagreement with the open judge (D142), so
   vendor-only frames were not selected for it; the counts are a description and not a rate.

Standing: the registration names the quantity and pins no statistic, was written for three live
judges, and this was computed after every result was known. It is therefore `post_hoc`, not a
registered outcome. The rater is taken as the truth throughout, which is the assumption a
shared over-call frame most directly questions: such a frame is a common judge error or a
rater error, and nothing here tells the two apart. No label and no published figure changes.
"""

from __future__ import annotations

import json
import math
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

from scipy.stats import fisher_exact

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from cluster_posthoc import _FRAMES_PATH, _judge_error_block, canonicalise, wilson_ci  # noqa: E402
from net_overcall_posthoc import ALPHA  # noqa: E402
from vernier.agreement.core import (  # noqa: E402
    _cohens_kappa_from_pairs,
    _gwet_ac1_from_pairs,
    _raw_agreement_from_pairs,
)

_LABELS = _ROOT / "data" / "labels" / "caio"
_PRIMARY_PATH = _LABELS / "primary.json"
_REVIEW_PATH = _LABELS / "review.json"
_OUT_PATH = _ROOT / "data" / "judge_error_dependence_posthoc.json"

_VENDOR, _OPEN = ("gemini-2.5-flash", "g"), ("qwen3-vl", "q")
_CORPORA = ("egocentric-10k", "epic-kitchens-100", "ego4d")
_BINARY_TASKS = ("hand_ge1", "manipulation")
_VIEWS: dict[str, tuple[Any, tuple[object, ...]]] = {
    "hand_count_ternary": (lambda a: int(a["h"]), (0, 1, 2)),
    "hand_ge1": (lambda a: a["h"] >= 1, (False, True)),
    "manipulation": (lambda a: bool(a["m"]), (False, True)),
}


def _binary(task: str, answer: dict[str, Any]) -> bool:
    value: bool = _VIEWS[task][0](answer)
    return value


def load() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Every gold-pool frame, the primary-labelled ones, and the review labels by frame."""
    pool = json.loads(_FRAMES_PATH.read_text())
    for f in pool:
        if f["g"] is None or f["q"] is None or f["q"]["s"] != "ok":
            raise SystemExit(f"frame {f['id']} lacks an answer from one of the two judges")
    labelled = [f for f in pool if f.get("r")]
    primary = {r["frame_id"]: r for r in json.loads(_PRIMARY_PATH.read_text())}
    review = {r["frame_id"]: r for r in json.loads(_REVIEW_PATH.read_text())}
    if {f["id"] for f in labelled} != set(primary):
        raise SystemExit("frames.json's rater-labelled frames are not the primary pass's frames")
    for f in labelled:
        p = primary[f["id"]]
        if f["r"]["h"] != p["hands_visible"] or bool(f["r"]["m"]) != bool(p["manipulation"]):
            raise SystemExit(f"frames.json rater fields differ from primary.json for {f['id']}")
    if not set(review) <= set(primary):
        raise SystemExit("a review label has no primary label")
    return pool, labelled, review


def agreement_block(frames: list[dict[str, Any]]) -> dict[str, Any]:
    """Judge against judge on `frames`: no human label enters."""
    out: dict[str, Any] = {"n": len(frames)}
    for view, (fn, categories) in _VIEWS.items():
        pairs = [(fn(f["g"]), fn(f["q"])) for f in frames]
        agree = sum(1 for a, b in pairs if a == b)
        out[view] = {
            "n_agree": agree,
            "raw_agreement": _raw_agreement_from_pairs(pairs),
            "raw_agreement_wilson": wilson_ci(agree, len(pairs)),
            "ac1": _gwet_ac1_from_pairs(pairs, categories),
            "kappa": _cohens_kappa_from_pairs(pairs, categories),
        }
    return out


def phi(both: int, a_only: int, b_only: int, neither: int) -> float | None:
    """The phi coefficient of a 2x2 table; `None` where a margin is empty and it is undefined.

    `vernier.agreement.dependence.judge_error_dependence` returns 0.0 in that case, so that an
    undefined pair does not distort a mean over pairs. Here there is one pair and the file says
    undefined.
    """
    denominator = math.sqrt((both + a_only) * (b_only + neither) * (both + b_only) * (a_only + neither))
    return None if denominator == 0 else (both * neither - a_only * b_only) / denominator


def _hypergeom_pmf(n: int, a: int, b: int) -> dict[int, Fraction]:
    """P(shared = k) when `a` and `b` of `n` frames are marked independently of each other."""
    total = math.comb(n, b)
    return {
        k: Fraction(math.comb(a, k) * math.comb(n - a, b - k), total)
        for k in range(max(0, a + b - n), min(a, b) + 1)
    }


def shared_at_least_p(strata: list[tuple[int, int, int, int]]) -> dict[str, Any]:
    """Exact P(total shared >= observed) over independent strata, margins fixed in each.

    Each stratum is (both, a_only, b_only, neither). One stratum is the one-sided Fisher exact
    test. Arithmetic is rational until the last division, so the value does not depend on the
    machine.
    """
    dist: dict[int, Fraction] = {0: Fraction(1)}
    observed = 0
    expected = Fraction(0)
    for both, a_only, b_only, neither in strata:
        n, a, b = both + a_only + b_only + neither, both + a_only, both + b_only
        observed += both
        if n == 0:
            continue
        expected += Fraction(a * b, n)
        pmf = _hypergeom_pmf(n, a, b)
        nxt: dict[int, Fraction] = {}
        for s, ps in dist.items():
            for k, pk in pmf.items():
                nxt[s + k] = nxt.get(s + k, Fraction(0)) + ps * pk
        dist = nxt
    tail = sum((p for s, p in dist.items() if s >= observed), Fraction(0))
    return {
        "n_strata": len(strata),
        "shared_observed": observed,
        "shared_expected_if_independent": float(expected),
        "p_one_sided_at_least_observed": float(tail),
    }


def table(frames: list[dict[str, Any]], wrong_g: Any, wrong_q: Any) -> tuple[int, int, int, int]:
    both = sum(1 for f in frames if wrong_g(f) and wrong_q(f))
    g_only = sum(1 for f in frames if wrong_g(f) and not wrong_q(f))
    q_only = sum(1 for f in frames if wrong_q(f) and not wrong_g(f))
    return both, g_only, q_only, len(frames) - both - g_only - q_only


def table_block(cells: tuple[int, int, int, int]) -> dict[str, Any]:
    both, g_only, q_only, neither = cells
    _, p_two = fisher_exact([[both, g_only], [q_only, neither]])
    exact = shared_at_least_p([cells])
    return {
        "n": sum(cells),
        "both_judges_wrong": both,
        "vendor_only_wrong": g_only,
        "open_only_wrong": q_only,
        "neither_wrong": neither,
        "phi": phi(*cells),
        "shared_expected_if_independent": exact["shared_expected_if_independent"],
        "fisher_exact_p_two_sided": float(p_two),
        "p_one_sided_at_least_observed": exact["p_one_sided_at_least_observed"],
    }


def dependence_block(frames: list[dict[str, Any]], task: str) -> dict[str, Any]:
    """Errors of the two judges against the primary label on `frames`, for one binary task."""

    def wrong(jkey: str) -> Any:
        return lambda f: _binary(task, f[jkey]) != _binary(task, f["r"])

    wg, wq = wrong("g"), wrong("q")
    negative = [f for f in frames if not _binary(task, f["r"])]
    positive = [f for f in frames if _binary(task, f["r"])]
    over, under = table(negative, wg, wq), table(positive, wg, wq)
    n_over_g, n_over_q = over[0] + over[1], over[0] + over[2]
    return {
        "all_errors": table_block(table(frames, wg, wq)),
        "overcalls_given_rater_negative": table_block(over),
        "undercalls_given_rater_positive": table_block(under),
        "errors_given_rater_label": shared_at_least_p([over, under]),
        "overcall_frames": {
            "vendor": n_over_g,
            "open": n_over_q,
            "sum_over_judges": n_over_g + n_over_q,
            "shared": over[0],
            "distinct": over[0] + over[1] + over[2],
            "share_of_open_overcalls_also_vendor": None if n_over_q == 0 else over[0] / n_over_q,
            "share_of_vendor_overcalls_also_open": None if n_over_g == 0 else over[0] / n_over_g,
        },
    }


def stratified_by_corpus(frames: list[dict[str, Any]], task: str) -> dict[str, Any]:
    """The exact tests with the corpus added to the strata.

    Over-call rates differ between corpora, so two judges that err independently inside each
    corpus would still share more frames than the pooled margins predict. This is the test that
    takes that out.
    """

    def wrong(jkey: str) -> Any:
        return lambda f: _binary(task, f[jkey]) != _binary(task, f["r"])

    wg, wq = wrong("g"), wrong("q")
    over, both_strata = [], []
    for corpus in _CORPORA:
        arm = [f for f in frames if f["corpus"] == corpus]
        neg = table([f for f in arm if not _binary(task, f["r"])], wg, wq)
        pos = table([f for f in arm if _binary(task, f["r"])], wg, wq)
        over.append(neg)
        both_strata.extend([neg, pos])
    return {
        "overcalls_given_rater_negative_and_corpus": shared_at_least_p(over),
        "errors_given_rater_label_and_corpus": shared_at_least_p(both_strata),
    }


def review_by_overcall_cell(
    frames: list[dict[str, Any]], review: dict[str, dict[str, Any]], task: str
) -> dict[str, Any]:
    def over(jkey: str, f: dict[str, Any]) -> bool:
        return _binary(task, f[jkey]) and not _binary(task, f["r"])

    cells = {
        "both_judges": [f for f in frames if over("g", f) and over("q", f)],
        "vendor_only": [f for f in frames if over("g", f) and not over("q", f)],
        "open_only": [f for f in frames if over("q", f) and not over("g", f)],
    }
    out: dict[str, Any] = {}
    for name, fs in cells.items():
        read = [f for f in fs if f["id"] in review]
        out[name] = {
            "frames": len(fs),
            "reviewed": len(read),
            "reversed_by_review": sum(
                1
                for f in read
                if _binary(
                    task,
                    {"h": review[f["id"]]["hands_visible"], "m": review[f["id"]]["manipulation"]},
                )
                != _binary(task, f["r"])
            ),
        }
    return out


def run() -> dict[str, Any]:
    pool, labelled, review = load()

    agreement = {"gold_pools": agreement_block(pool), "primary_labelled": agreement_block(labelled)}
    agreement["gold_pools_per_corpus"] = {
        c: agreement_block([f for f in pool if f["corpus"] == c]) for c in _CORPORA
    }

    dependence: dict[str, Any] = {}
    for task in _BINARY_TASKS:
        block = dependence_block(labelled, task)
        block["stratified_by_corpus"] = stratified_by_corpus(labelled, task)
        block["per_corpus_overcall_frames"] = {
            c: dependence_block([f for f in labelled if f["corpus"] == c], task)["overcall_frames"]
            for c in _CORPORA
        }
        block["review_by_overcall_cell"] = review_by_overcall_cell(labelled, review, task)
        dependence[task] = block

    # The counts this file splits are the committed direction-of-error counts, not a recount.
    for (jname, jkey), field in ((_VENDOR, "vendor"), (_OPEN, "open")):
        committed = _judge_error_block(labelled, jkey)
        for task in _BINARY_TASKS:
            if dependence[task]["overcall_frames"][field] != committed[task]["over"]:
                raise SystemExit(f"{jname} {task}: over-call count differs from the direction-of-error block")

    def p(task: str, key: str, sub: str | None = None) -> float:
        block = dependence[task][key] if sub is None else dependence[task][key][sub]
        value: float = block["p_one_sided_at_least_observed"]
        return value

    tests = {
        f"{task}.{name}": value
        for task in _BINARY_TASKS
        for name, value in (
            ("overcalls_given_rater_negative", p(task, "overcalls_given_rater_negative")),
            ("errors_given_rater_label", p(task, "errors_given_rater_label")),
            (
                "overcalls_given_rater_negative_and_corpus",
                p(task, "stratified_by_corpus", "overcalls_given_rater_negative_and_corpus"),
            ),
            (
                "errors_given_rater_label_and_corpus",
                p(task, "stratified_by_corpus", "errors_given_rater_label_and_corpus"),
            ),
        )
    }
    summary = {
        "n_exact_tests": len(tests),
        "exact_tests_below_alpha": sorted(k for k, v in tests.items() if v < ALPHA),
        "exact_tests_not_below_alpha": sorted(k for k, v in tests.items() if v >= ALPHA),
        "independence_rejected_on_every_test": all(v < ALPHA for v in tests.values()),
        "independence_rejected_on_no_test": all(v >= ALPHA for v in tests.values()),
        "overcall_frames_sum_over_judges_and_tasks": sum(
            dependence[t]["overcall_frames"]["sum_over_judges"] for t in _BINARY_TASKS
        ),
        "overcall_frames_distinct_per_task_summed": sum(
            dependence[t]["overcall_frames"]["distinct"] for t in _BINARY_TASKS
        ),
        "registered_unit_statistic_manipulation_phi": dependence["manipulation"]["all_errors"]["phi"],
    }

    return {
        "decision": "D158",
        "status": "post_hoc",
        "registered_quantity": (
            "docs/PRE-REGISTRATION.md, 'Statistics, chosen now', row 'Judge-judge agreement': pairwise "
            "AC1 and kappa plus an explicit judge-error-dependence estimate. The registration pins no "
            "statistic for the estimate and was written for three live judges; the panel that ran is "
            "the vendor's stored labels and one open judge (D042). Computed after every result was "
            "known, so this file is post hoc and not a registered outcome."
        ),
        "alpha": ALPHA,
        "multiplicity": "none applied; every p-value is raw",
        "tests": {
            "fisher_exact_p_two_sided": "Fisher's exact test of the 2x2 table of the two judges' errors",
            "p_one_sided_at_least_observed": (
                "probability of at least the observed number of frames on which both judges err, "
                "margins fixed in each stratum and the judges independent within it; exact, summed "
                "over strata by convolution"
            ),
        },
        "truth": "the rater's primary pass; a frame both judges over-call is a common judge error or a rater error",
        "judges": {"vendor": _VENDOR[0], "open": _OPEN[0]},
        "n_gold_pool": len(pool),
        "n_primary": len(labelled),
        "judge_judge_agreement": agreement,
        "error_dependence": dependence,
        "exact_tests_one_sided_p": tests,
        "summary": summary,
    }


def render(payload: dict[str, Any]) -> str:
    return json.dumps(canonicalise(payload), indent=2, allow_nan=False) + "\n"


def main() -> int:
    payload = run()
    _OUT_PATH.write_text(render(payload))
    print(f"wrote {_OUT_PATH.relative_to(_ROOT)}")
    for task in _BINARY_TASKS:
        o = payload["error_dependence"][task]["overcall_frames"]
        print(
            f"{task}: vendor {o['vendor']} + open {o['open']} over-calls are {o['distinct']} distinct frames "
            f"({o['shared']} shared)"
        )
    for name, value in payload["exact_tests_one_sided_p"].items():
        print(f"  {name}: p = {value:.4g}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
