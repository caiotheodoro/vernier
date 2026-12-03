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

`audit` (D162, post hoc; a hostile reading of the blocks above, none of whose fields it changes):

5. `multiplicity`: the eight exact tests under Bonferroni and Holm's step-down, in rational
   arithmetic. Eight raw p-values were printed and the paper quoted one of them.
6. `fragility`: for each exact test, the smallest shared count that rejects at the file's level
   with the margins held, and how far the observed count is from it. "Rejected on one task and
   not on the other" is a statement about counts on either side of a threshold.
7. `overcall_odds_ratio`: the exact conditional interval for the odds ratio of the two judges'
   over-calls on rater-negative frames, pooled and with the corpus in the strata. Whether the
   two tasks differ in dependence is read from these, not from two p-values either side of a
   level.
8. `review_label_sensitivity`: the eight tests rerun with the rater's blind review label in
   place of the primary label wherever the review pass read the frame.
9. `ppi_arm_dependence`: the gold-corrected prevalences and margins are printed for two model
   arms, the vendor's stored labels and the open judge. Both are rectified on the same gold
   frames against the same rater. The covariance of the two estimates through those frames, and
   so their correlation, is computed from the frames; each arm's value and standard error is
   checked against `data/margin_exploratory.json` before anything is written.

`gold_selection_power` (D192, post hoc; a fourth hostile reading, of D181's `gold_selection_check`,
none of whose fields it changes): D181 compared the model's positive rate on the gold frames with
its rate on the unlabelled frames in twelve cells, found no test below the level and called that
weak reassurance. This block says how weak, from the same counts: per cell, the smallest
difference in rate that test could have put below the level with the pooled count fixed; and per
task and model arm, one exact test over the three corpora together.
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
from vernier.estimation.ppi import _Z  # noqa: E402

_LABELS = _ROOT / "data" / "labels" / "caio"
_PRIMARY_PATH = _LABELS / "primary.json"
_REVIEW_PATH = _LABELS / "review.json"
_OUT_PATH = _ROOT / "data" / "judge_error_dependence_posthoc.json"
_STORED_PATH = _ROOT / "data" / "rung1_stored_labels.json"
_MEMBERSHIP = _ROOT / "data" / "membership"
_MARGIN_PATH = _ROOT / "data" / "margin_exploratory.json"
_ARM_SAMPLE = {"egocentric-10k": "E10k-ego", "epic-kitchens-100": "E10k-epic", "ego4d": "E10k-ego4d"}
# The task names of `data/margin_exploratory.json` beside this file's.
_MARGIN_TASK = {"hand_ge1": "hand_count", "manipulation": "manipulation"}
_COMPARISONS = (("egocentric-10k", "epic-kitchens-100"), ("egocentric-10k", "ego4d"))
# Odds ratios are searched on a grid of this step; the limits are exact on the grid.
_PSI_BITS = 40
_CI_TAIL = Fraction(1, 40)  # each tail of a two-sided 95% interval
# How closely a value recomputed here must match the one `scripts/margin_analysis.py` committed.
_RECOMPUTE_TOL = 1e-9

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


def _shared_distribution(
    strata: list[tuple[int, int, int, int]],
) -> tuple[int, Fraction, dict[int, Fraction]]:
    """Observed shared count, its expectation and its exact null distribution over `strata`."""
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
    return observed, expected, dist


def _tail(dist: dict[int, Fraction], at_least: int) -> Fraction:
    return sum((p for s, p in dist.items() if s >= at_least), Fraction(0))


def shared_at_least_p(strata: list[tuple[int, int, int, int]]) -> dict[str, Any]:
    """Exact P(total shared >= observed) over independent strata, margins fixed in each.

    Each stratum is (both, a_only, b_only, neither). One stratum is the one-sided Fisher exact
    test. Arithmetic is rational until the last division, so the value does not depend on the
    machine.
    """
    observed, expected, dist = _shared_distribution(strata)
    tail = _tail(dist, observed)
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


def test_strata(frames: list[dict[str, Any]], task: str) -> dict[str, list[tuple[int, int, int, int]]]:
    """The strata of each of the four exact tests of `task`, by the name the file gives the test."""

    def wrong(jkey: str) -> Any:
        return lambda f: _binary(task, f[jkey]) != _binary(task, f["r"])

    wg, wq = wrong("g"), wrong("q")

    def cells(fs: list[dict[str, Any]], positive: bool) -> tuple[int, int, int, int]:
        return table([f for f in fs if _binary(task, f["r"]) is positive], wg, wq)

    arms = [[f for f in frames if f["corpus"] == c] for c in _CORPORA]
    return {
        "overcalls_given_rater_negative": [cells(frames, False)],
        "errors_given_rater_label": [cells(frames, False), cells(frames, True)],
        "overcalls_given_rater_negative_and_corpus": [cells(arm, False) for arm in arms],
        "errors_given_rater_label_and_corpus": [c for arm in arms for c in (cells(arm, False), cells(arm, True))],
    }


test_strata.__test__ = False  # type: ignore[attr-defined]  # not a pytest test, whatever its name


def multiplicity_block(tails: dict[str, Fraction], alpha: Fraction) -> dict[str, Any]:
    """Bonferroni and Holm over `tails`, exact. Both hold under any dependence between the tests,
    which matters here: the four tests of a task are nested versions of one comparison."""
    m = len(tails)
    order = sorted(tails, key=lambda k: (tails[k], k))
    holm: dict[str, Fraction] = {}
    running = Fraction(0)
    for i, name in enumerate(order):
        running = max(running, min(Fraction(1), (m - i) * tails[name]))
        holm[name] = running
    bonferroni = {name: min(Fraction(1), m * tails[name]) for name in tails}
    return {
        "n_tests": m,
        "family": "every exact one-sided test this file reports, both tasks",
        "bonferroni_p": {name: float(bonferroni[name]) for name in tails},
        "holm_p": {name: float(holm[name]) for name in tails},
        "below_alpha_after_holm": sorted(k for k, v in holm.items() if v < alpha),
        "below_alpha_raw_and_not_after_holm": sorted(
            k for k in tails if tails[k] < alpha and not holm[k] < alpha
        ),
    }


def fragility_block(strata: list[tuple[int, int, int, int]], alpha: Fraction) -> dict[str, Any]:
    """Where the observed shared count sits against the count at which the exact test rejects."""
    observed, _, dist = _shared_distribution(strata)
    lowest, highest = min(dist), max(dist)
    critical = next((k for k in range(lowest, highest + 1) if _tail(dist, k) < alpha), None)
    rejects = _tail(dist, observed) < alpha
    out: dict[str, Any] = {
        "shared_observed": observed,
        "shared_possible": {"min": lowest, "max": highest},
        "smallest_p_attainable": float(_tail(dist, highest)),
        "smallest_shared_count_that_rejects": critical,
        "rejects": rejects,
        "p_with_one_more_shared_frame": None if observed >= highest else float(_tail(dist, observed + 1)),
        "p_with_one_fewer_shared_frame": None if observed <= lowest else float(_tail(dist, observed - 1)),
    }
    if critical is None:
        out["shared_frames_from_the_other_verdict"] = None
    else:
        # Rejecting: how many shared frames must go for it to stop. Not rejecting: how many more
        # are needed for it to start.
        out["shared_frames_from_the_other_verdict"] = (observed - critical + 1) if rejects else (critical - observed)
    return out


def _conditional_weights(strata: list[tuple[int, int, int, int]]) -> dict[int, int]:
    """Unnormalised weights c_s of the total shared count under a common odds ratio psi:
    P(S = s) is proportional to c_s * psi**s (the convolution of noncentral hypergeometrics)."""
    weights: dict[int, int] = {0: 1}
    for both, a_only, b_only, neither in strata:
        n, a, b = both + a_only + b_only + neither, both + a_only, both + b_only
        nxt: dict[int, int] = {}
        for s, w in weights.items():
            for k in range(max(0, a + b - n), min(a, b) + 1):
                nxt[s + k] = nxt.get(s + k, 0) + w * math.comb(a, k) * math.comb(n - a, b - k)
        weights = nxt
    return weights


def _upper_tail_at(weights: dict[int, int], observed: int, psi_num: int) -> Fraction:
    """P(S >= observed) at psi = psi_num / 2**_PSI_BITS; integers throughout."""
    top = max(weights)
    scaled = {s: w * psi_num**s * (1 << (_PSI_BITS * (top - s))) for s, w in weights.items()}
    return Fraction(sum(v for s, v in scaled.items() if s >= observed), sum(scaled.values()))


def _smallest_psi(weights: dict[int, int], observed: int, target: Fraction, *, strict: bool) -> int:
    """Smallest grid psi at which P(S >= observed) exceeds `target` (or reaches it, if not
    `strict`). The tail is increasing in psi, so a bisection on the integer numerator finds it."""

    def reached(num: int) -> bool:
        tail = _upper_tail_at(weights, observed, num)
        return tail > target if strict else tail >= target

    hi = 1 << _PSI_BITS
    while not reached(hi):
        hi <<= 1
    lo = 0
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if reached(mid):
            hi = mid
        else:
            lo = mid
    return hi


def odds_ratio_block(strata: list[tuple[int, int, int, int]]) -> dict[str, Any]:
    """Exact conditional two-sided 95% interval for the common odds ratio of the two judges'
    errors over `strata` (Cornfield's limits from Fisher's noncentral hypergeometric
    distribution). `None` for a limit that does not exist: 0 below when no frame is shared is
    written as 0.0, and no upper limit when every possible frame is shared.
    """
    weights = _conditional_weights(strata)
    observed = sum(c[0] for c in strata)
    lowest, highest = min(weights), max(weights)
    unit = 1 << _PSI_BITS
    lower = 0.0 if observed == lowest else _smallest_psi(weights, observed, _CI_TAIL, strict=False) / unit
    # Upper limit: the largest psi with P(S <= observed) >= tail, i.e. P(S >= observed + 1) <= 1 - tail.
    upper = (
        None
        if observed == highest
        else (_smallest_psi(weights, observed + 1, 1 - _CI_TAIL, strict=True) - 1) / unit
    )
    out: dict[str, Any] = {"n_strata": len(strata), "shared_observed": observed, "ci95": {"lo": lower, "hi": upper}}
    if len(strata) == 1:
        both, a_only, b_only, neither = strata[0]
        out["sample_odds_ratio"] = None if a_only * b_only == 0 else (both * neither) / (a_only * b_only)
    out["excludes_one"] = lower > 1.0
    return out


def _fmean(xs: list[Fraction]) -> Fraction:
    return sum(xs, Fraction(0)) / len(xs)


def _fcov(xs: list[Fraction], ys: list[Fraction]) -> Fraction:
    """Sample covariance with n - 1 below, as `vernier.estimation.ppi` takes its variances."""
    mx, my = _fmean(xs), _fmean(ys)
    return sum(((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)), Fraction(0)) / (len(xs) - 1)


def _ppi_arm(y: list[Fraction], f_gold: list[Fraction], f_unlabelled: list[Fraction]) -> dict[str, Any]:
    """PPI++ for a mean, in rational arithmetic, as `vernier.estimation.ppi.ppi_estimate` does it
    without clustering: the plug-in weight clipped to [0, 1], and the two variance terms."""
    n, big_n = len(y), len(f_unlabelled)
    var_f = _fcov(f_gold, f_gold)
    lam = min(Fraction(1), max(Fraction(0), _fcov(f_gold, y) / var_f)) if var_f > 0 else Fraction(0)
    residual = [yi - lam * fi for yi, fi in zip(y, f_gold, strict=True)]
    return {
        "lam": lam,
        "residual": residual,
        "value": lam * _fmean(f_unlabelled) + _fmean(residual),
        "variance": _fcov(residual, residual) / n + lam**2 * _fcov(f_unlabelled, f_unlabelled) / big_n,
        "gold_variance": _fcov(residual, residual) / n,
        "n_gold": n,
        "n_unlabelled": big_n,
    }


def _corr(cov: Fraction, var_a: Fraction, var_b: Fraction) -> float | None:
    return None if var_a * var_b == 0 else float(cov) / math.sqrt(float(var_a * var_b))


def ppi_arm_dependence(pool: list[dict[str, Any]], labelled: list[dict[str, Any]]) -> dict[str, Any]:
    """How far the vendor-arm and open-judge-arm gold-corrected estimates are two estimates.

    theta_j = lam_j * mean(f_j | unlabelled_j) + mean(y - lam_j * f_j | gold). The two unlabelled
    sets are disjoint (the vendor's 9,800 stored labels outside the gold pool; the open judge's
    answers on the pool's frames the rater did not label) and disjoint from the gold frames, so
    with the weights held, as the printed variances hold them, the only covariance is
    Cov(y - lam_v f_v, y - lam_o f_o) / n over the shared gold frames. A margin is a difference
    of two corpora's estimates on disjoint frames, so its two arms covary by the sum.
    """
    stored = json.loads(_STORED_PATH.read_text())
    if any(r["status"] != "ok" or r["judge"] != _VENDOR[0] for r in stored):
        raise SystemExit("a stored label is not an ok answer of the vendor's judge")
    committed = json.loads(_MARGIN_PATH.read_text())

    def close(ours: Fraction | float, theirs: float, what: str) -> None:
        if abs(float(ours) - theirs) > _RECOMPUTE_TOL:
            raise SystemExit(f"{what}: recomputed {float(ours)!r}, data/margin_exploratory.json has {theirs!r}")

    arms: dict[str, dict[str, dict[str, Any]]] = {}
    prevalence: dict[str, dict[str, Any]] = {}
    for corpus in _CORPORA:
        ids = {r["frame_id"] for r in json.loads((_MEMBERSHIP / f"{_ARM_SAMPLE[corpus]}.json").read_text())}
        vendor_unlabelled = [r for r in stored if r["frame_id"] in ids]
        in_pool = [f for f in pool if f["corpus"] == corpus]
        gold = [f for f in labelled if f["corpus"] == corpus]
        if {f["id"] for f in in_pool} & {r["frame_id"] for r in vendor_unlabelled}:
            raise SystemExit(f"{corpus}: the vendor arm's unlabelled frames overlap the gold pool")
        open_unlabelled = [f for f in in_pool if not f.get("r")]
        arms[corpus], prevalence[corpus] = {}, {}
        for task in _BINARY_TASKS:
            mtask = _MARGIN_TASK[task]
            y = [Fraction(_binary(task, f["r"])) for f in gold]
            vendor = _ppi_arm(
                y,
                [Fraction(_binary(task, f["g"])) for f in gold],
                [
                    Fraction(_binary(task, {"h": r["hands_visible"], "m": r["manipulation"]}))
                    for r in vendor_unlabelled
                ],
            )
            open_ = _ppi_arm(
                y,
                [Fraction(_binary(task, f["q"])) for f in gold],
                [Fraction(_binary(task, f["q"])) for f in open_unlabelled],
            )
            block = committed["vendor_full_arm"]["prevalence"][corpus][mtask]
            close(vendor["value"], block["value"], f"{corpus} {task} vendor-arm value")
            close(
                math.sqrt(float(vendor["variance"])),
                (block["ci"]["hi"] - block["ci"]["lo"]) / (2 * _Z),
                f"{corpus} {task} vendor-arm standard error",
            )
            cov = _fcov(vendor["residual"], open_["residual"]) / len(y)
            arms[corpus][task] = {"vendor": vendor, "open": open_, "cov": cov}
            diff_var = vendor["variance"] + open_["variance"] - 2 * cov
            prevalence[corpus][task] = {
                "n_gold_shared": len(y),
                "vendor_arm": {
                    "value": float(vendor["value"]),
                    "se": math.sqrt(float(vendor["variance"])),
                    "lambda": float(vendor["lam"]),
                    "n_unlabelled": vendor["n_unlabelled"],
                    "gold_share_of_variance": float(vendor["gold_variance"] / vendor["variance"]),
                },
                "open_arm": {
                    "value": float(open_["value"]),
                    "se": math.sqrt(float(open_["variance"])),
                    "lambda": float(open_["lam"]),
                    "n_unlabelled": open_["n_unlabelled"],
                    "gold_share_of_variance": float(open_["gold_variance"] / open_["variance"]),
                },
                "correlation_of_the_two_estimates": _corr(cov, vendor["variance"], open_["variance"]),
                "vendor_minus_open_pp": float(100 * (vendor["value"] - open_["value"])),
                "se_of_vendor_minus_open_pp": 100 * math.sqrt(float(diff_var)),
                "se_of_vendor_minus_open_if_independent_pp": 100
                * math.sqrt(float(vendor["variance"] + open_["variance"])),
            }

    margins: dict[str, dict[str, Any]] = {}
    for left, right in _COMPARISONS:
        name = f"{left}_minus_{right}"
        margins[name] = {}
        for task in _BINARY_TASKS:
            mtask = _MARGIN_TASK[task]
            a, b = arms[left][task], arms[right][task]
            var = {j: a[j]["variance"] + b[j]["variance"] for j in ("vendor", "open")}
            value = {j: 100 * (a[j]["value"] - b[j]["value"]) for j in ("vendor", "open")}
            cov = a["cov"] + b["cov"]
            for j, block in (
                ("vendor", committed["vendor_full_arm"]["comparisons"][name][mtask]),
                ("open", committed["comparisons"][name][mtask]),
            ):
                close(value[j], block["corrected_margin_pp"], f"{name} {task} {j}-arm margin")
                close(100 * math.sqrt(float(var[j])), block["se_pp"], f"{name} {task} {j}-arm margin standard error")
            margins[name][task] = {
                "vendor_arm_margin_pp": float(value["vendor"]),
                "open_arm_margin_pp": float(value["open"]),
                "correlation_of_the_two_margins": _corr(cov, var["vendor"], var["open"]),
                "vendor_minus_open_pp": float(value["vendor"] - value["open"]),
                "se_of_vendor_minus_open_pp": 100 * math.sqrt(float(var["vendor"] + var["open"] - 2 * cov)),
                "se_of_vendor_minus_open_if_independent_pp": 100 * math.sqrt(float(var["vendor"] + var["open"])),
            }

    def correlations(block: dict[str, dict[str, Any]], key: str) -> list[float]:
        return [v[key] for per_task in block.values() for v in per_task.values() if v[key] is not None]

    prev_r = correlations(prevalence, "correlation_of_the_two_estimates")
    margin_r = correlations(margins, "correlation_of_the_two_margins")
    return {
        "what": (
            "correlation between the gold-corrected estimate with the vendor's stored labels as the "
            "model arm and the one with the open judge as the model arm, through the gold frames and "
            "rater labels both are rectified on"
        ),
        "assumes": (
            "gold frames an independent sample, as every printed interval assumes; the tuning weights "
            "held at their plug-in values, as the printed variances hold them; the rater as truth. "
            "Each recomputed value and standard error matched data/margin_exploratory.json to "
            f"{_RECOMPUTE_TOL:g} before this was written."
        ),
        "prevalence": prevalence,
        "margins": margins,
        "summary": {
            "prevalence_correlation_min": min(prev_r),
            "prevalence_correlation_max": max(prev_r),
            "margin_correlation_min": min(margin_r),
            "margin_correlation_max": max(margin_r),
            "n_prevalence_cells": len(prev_r),
            "n_margins": len(margin_r),
        },
    }


def review_label_sensitivity(
    labelled: list[dict[str, Any]], review: dict[str, dict[str, Any]], alpha: Fraction
) -> dict[str, Any]:
    """The eight exact tests with the rater's blind review label in place of the primary label
    on every frame the review pass read. A reversed label moves the frame to the other rater
    stratum and turns a shared over-call into a frame both judges got right, so the margins move
    with it; this is the test rerun, not a count subtracted. The review set was chosen by
    disagreement with the open judge (D142), so no frame only the vendor over-called was read:
    the substitution can remove shared and open-only errors and cannot remove vendor-only ones.
    """
    swapped = [
        {**f, "r": {"h": review[f["id"]]["hands_visible"], "m": review[f["id"]]["manipulation"]}}
        if f["id"] in review
        else f
        for f in labelled
    ]
    tests: dict[str, Any] = {}
    for task in _BINARY_TASKS:
        for name, cells in test_strata(swapped, task).items():
            observed, expected, dist = _shared_distribution(cells)
            tail = _tail(dist, observed)
            tests[f"{task}.{name}"] = {
                "shared_observed": observed,
                "shared_expected_if_independent": float(expected),
                "p_one_sided_at_least_observed": float(tail),
                "below_alpha": tail < alpha,
            }
    return {
        "labels": "the review label where the review pass read the frame, the primary label elsewhere",
        "n_frames_with_a_review_label": sum(1 for f in labelled if f["id"] in review),
        "selection": (
            "review frames were chosen by disagreement with the open judge (D142); the substitution is "
            "one-sided by construction and is a sensitivity reading, not a second truth"
        ),
        "tests": tests,
        "below_alpha": sorted(k for k, v in tests.items() if v["below_alpha"]),
    }


_QUOTED_TEST = "overcalls_given_rater_negative_and_corpus"


def _holm(tails: dict[str, Fraction]) -> dict[str, Fraction]:
    """Holm's step-down adjusted p-values over `tails`, exact."""
    m = len(tails)
    out: dict[str, Fraction] = {}
    running = Fraction(0)
    for i, name in enumerate(sorted(tails, key=lambda k: (tails[k], k))):
        running = max(running, min(Fraction(1), (m - i) * tails[name]))
        out[name] = running
    return out


def _informative(strata: list[tuple[int, int, int, int]]) -> tuple[tuple[int, int, int, int], ...]:
    """The strata in which the shared count can take more than one value, in a fixed order.

    A stratum in which either judge errs on no frame or on every frame fixes the shared count,
    multiplies the null distribution by one and leaves the test what it was without it. Two
    tests with the same informative strata are one test under two names.
    """
    kept = []
    for both, a_only, b_only, neither in strata:
        n, a, b = both + a_only + b_only + neither, both + a_only, both + b_only
        if n and max(0, a + b - n) < min(a, b):
            kept.append((both, a_only, b_only, neither))
    return tuple(sorted(kept))


def _named_families(
    strata: dict[str, list[tuple[int, int, int, int]]], tails: dict[str, Fraction]
) -> tuple[list[list[str]], list[str], dict[str, tuple[str, list[str]]]]:
    """The groups of identical tests, one name per distinct test, and D171's six families."""
    quoted = f"manipulation.{_QUOTED_TEST}"
    quoted_hand = f"hand_ge1.{_QUOTED_TEST}"
    # One name per distinct test, the quoted name kept where it is one of the duplicates.
    by_signature: dict[tuple[str, tuple[tuple[int, int, int, int], ...]], list[str]] = {}
    for name in strata:
        by_signature.setdefault((name.split(".")[0], _informative(strata[name])), []).append(name)
    groups = sorted(sorted(g, key=lambda k: (not k.endswith(_QUOTED_TEST), k)) for g in by_signature.values())
    for group in groups:
        if len({tails[k] for k in group}) != 1:
            raise SystemExit(f"{group}: tests with the same informative strata differ in p-value")
    distinct = sorted(g[0] for g in groups)
    families: dict[str, tuple[str, list[str]]] = {
        "all_tests_both_tasks": ("every exact test of the file, both tasks: the family D162 used", sorted(tails)),
        "distinct_tests_both_tasks": (
            "the same with tests that are identical at these counts taken once",
            distinct,
        ),
        "overcall_tests_both_tasks": (
            "the tests of shared over-calls, pooled and with the corpus in the strata, both tasks",
            sorted(k for k in tails if ".overcalls_" in k),
        ),
        "tests_of_manipulation": (
            "the four tests of the manipulation task",
            sorted(k for k in tails if k.startswith("manipulation.")),
        ),
        "quoted_test_both_tasks": ("the test the paper quotes, on each of the two tasks", [quoted_hand, quoted]),
        "quoted_test_alone": ("the one test the paper quotes on manipulation: the raw p-value", [quoted]),
    }
    return groups, distinct, families


def family_sensitivity_block(
    strata: dict[str, list[tuple[int, int, int, int]]], tails: dict[str, Fraction], alpha: Fraction
) -> dict[str, Any]:
    """D171: Holm's verdict on the test the paper quotes, under every family a reader could name.

    D162 applied Holm over all the tests of the file and the paper printed that one adjusted
    value. No family was registered, and the size of the family decides the verdict here. The
    families below are fixed by the names of the tests, not by their p-values; they were still
    written down after every p-value was known, and the block says so.
    """
    quoted = f"manipulation.{_QUOTED_TEST}"
    quoted_hand = f"hand_ge1.{_QUOTED_TEST}"
    groups, distinct, families = _named_families(strata, tails)
    out: dict[str, Any] = {}
    for name, (what, members) in families.items():
        holm = _holm({k: tails[k] for k in members})
        out[name] = {
            "what": what,
            "n_tests": len(members),
            "members": members,
            "holm_p": {k: float(holm[k]) for k in members},
            "below_alpha_after_holm": sorted(k for k in members if holm[k] < alpha),
            "quoted_manipulation_test_holm_p": float(holm[quoted]),
        }
    corrected = [n for n in out if out[n]["n_tests"] > 1]
    rejecting = [n for n in corrected if quoted in out[n]["below_alpha_after_holm"]]
    return {
        "decision": "D171",
        "status": "post_hoc",
        "scope": (
            "added to the D158 file by a second hostile reading, of D162's Holm correction; no field "
            "outside this block changed"
        ),
        "how_the_families_were_chosen": (
            "by the names of the tests, after every p-value was known; none was registered, and D162's, "
            "the largest, was chosen after the results too"
        ),
        "identical_tests": [g for g in groups if len(g) > 1],
        "n_distinct_tests": len(distinct),
        "families": out,
        "summary": {
            "n_families_with_a_correction": len(corrected),
            "families_in_which_the_quoted_manipulation_test_is_below_alpha": rejecting,
            "n_families_in_which_the_quoted_manipulation_test_is_below_alpha": len(rejecting),
            "largest_family_in_which_it_is_below_alpha": max((out[n]["n_tests"] for n in rejecting), default=0),
            "smallest_family_in_which_it_is_not": min(
                (out[n]["n_tests"] for n in corrected if n not in rejecting), default=0
            ),
            "quoted_manipulation_test_holm_p_min": min(out[n]["quoted_manipulation_test_holm_p"] for n in corrected),
            "quoted_manipulation_test_holm_p_max": max(out[n]["quoted_manipulation_test_holm_p"] for n in corrected),
            "n_families_in_which_the_quoted_hand_test_is_below_alpha": sum(
                1 for n in out if quoted_hand in out[n]["below_alpha_after_holm"]
            ),
            "n_tests_below_alpha_in_every_family_they_are_in": sum(
                1
                for k in tails
                if all(k in out[n]["below_alpha_after_holm"] for n in out if k in out[n]["members"])
            ),
        },
    }


def audit_block(
    pool: list[dict[str, Any]],
    labelled: list[dict[str, Any]],
    review: dict[str, dict[str, Any]],
    tests: dict[str, float],
) -> dict[str, Any]:
    """D162: what a hostile reader asks of the blocks above. Changes none of their fields."""
    alpha = Fraction(str(ALPHA))
    strata = {
        f"{task}.{name}": cells for task in _BINARY_TASKS for name, cells in test_strata(labelled, task).items()
    }
    tails: dict[str, Fraction] = {}
    for name, cells in strata.items():
        observed, _, dist = _shared_distribution(cells)
        tails[name] = _tail(dist, observed)
        if float(tails[name]) != tests[name]:
            raise SystemExit(f"{name}: the audit's strata do not reproduce the file's p-value")
    odds: dict[str, Any] = {}
    for task in _BINARY_TASKS:
        odds[task] = {
            "overcalls_given_rater_negative": odds_ratio_block(strata[f"{task}.overcalls_given_rater_negative"]),
            "overcalls_given_rater_negative_and_corpus": odds_ratio_block(
                strata[f"{task}.overcalls_given_rater_negative_and_corpus"]
            ),
        }

    def overlap(key: str) -> bool:
        a, b = (odds[t][key]["ci95"] for t in _BINARY_TASKS)
        a_hi = math.inf if a["hi"] is None else a["hi"]
        b_hi = math.inf if b["hi"] is None else b["hi"]
        return bool(a["lo"] <= b_hi and b["lo"] <= a_hi)

    quoted = "overcalls_given_rater_negative_and_corpus"
    multiplicity = multiplicity_block(tails, alpha)
    fragility = {name: fragility_block(cells, alpha) for name, cells in strata.items()}
    under_review = review_label_sensitivity(labelled, review, alpha)
    return {
        "decision": "D162",
        "status": "post_hoc",
        "scope": "added to the D158 file by a later hostile reading; no field outside this block changed",
        "multiplicity": multiplicity,
        "fragility": fragility,
        "overcall_odds_ratio": {
            "what": (
                "exact conditional 95% interval for the odds ratio between the two judges' over-calls on "
                "rater-negative frames; one common ratio across corpora in the stratified version"
            ),
            "grid_step": 2.0**-_PSI_BITS,
            **odds,
            "task_intervals_overlap": {
                "pooled_intervals_overlap": overlap("overcalls_given_rater_negative"),
                "corpus_stratified_intervals_overlap": overlap(quoted),
            },
        },
        "review_label_sensitivity": under_review,
        "ppi_arm_dependence": ppi_arm_dependence(pool, labelled),
        "summary": {
            "test_the_paper_quotes": quoted,
            "quoted_manipulation_test_below_alpha_after_holm": f"manipulation.{quoted}"
            in multiplicity["below_alpha_after_holm"],
            "quoted_manipulation_test_holm_p": multiplicity["holm_p"][f"manipulation.{quoted}"],
            "n_tests_below_alpha_after_holm": len(multiplicity["below_alpha_after_holm"]),
            "quoted_hand_test_shared_frames_short_of_rejecting": fragility[f"hand_ge1.{quoted}"][
                "shared_frames_from_the_other_verdict"
            ],
            "quoted_manipulation_test_shared_frames_above_not_rejecting": fragility[f"manipulation.{quoted}"][
                "shared_frames_from_the_other_verdict"
            ],
            "tasks_differ_in_overcall_dependence": not overlap(quoted),
            "quoted_manipulation_test_below_alpha_under_review_labels": under_review["tests"][
                f"manipulation.{quoted}"
            ]["below_alpha"],
            "quoted_manipulation_test_p_under_review_labels": under_review["tests"][f"manipulation.{quoted}"][
                "p_one_sided_at_least_observed"
            ],
            "tests_below_alpha_under_review_labels": len(under_review["below_alpha"]),
        },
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


def _two_sided(dist: dict[int, Fraction], observed: int) -> dict[str, Fraction]:
    """Two two-sided p-values of an exact test whose null distribution is `dist`.

    `doubled` is twice the smaller tail, capped at one. `point_probability` is the probability of
    every count no more likely than the observed one, as Fisher's exact test takes it. Neither is
    the right one; they differ because the distribution is not symmetric.
    """
    upper = _tail(dist, observed)
    lower = sum((p for s, p in dist.items() if s <= observed), Fraction(0))
    at = dist[observed]
    return {
        "doubled": min(Fraction(1), 2 * min(upper, lower)),
        "point_probability": sum((p for p in dist.values() if p <= at), Fraction(0)),
    }


_SIDES = ("one_sided", "doubled", "point_probability")


def sidedness_block(
    strata: dict[str, list[tuple[int, int, int, int]]], tails: dict[str, Fraction], alpha: Fraction
) -> dict[str, Any]:
    """D181: D171's families again, with each exact test read two-sided.

    Every exact test of the file is one-sided: the probability of at least the observed number of
    shared frames. No side was registered. D171 varied the family and held the side; a reader who
    takes the test two-sided has larger raw values before any family is chosen.
    """
    quoted = f"manipulation.{_QUOTED_TEST}"
    quoted_hand = f"hand_ge1.{_QUOTED_TEST}"
    _, _, families = _named_families(strata, tails)
    p: dict[str, dict[str, Fraction]] = {side: {} for side in _SIDES}
    lower_tail: list[str] = []
    for name, cells in strata.items():
        observed, _, dist = _shared_distribution(cells)
        two = _two_sided(dist, observed)
        p["one_sided"][name] = tails[name]
        p["doubled"][name] = two["doubled"]
        p["point_probability"][name] = two["point_probability"]
        if tails[name] > sum((q for s, q in dist.items() if s <= observed), Fraction(0)):
            lower_tail.append(name)
        if two["point_probability"] < tails[name] or two["doubled"] < tails[name]:
            raise SystemExit(f"{name}: a two-sided p-value is below the one-sided one")
    out: dict[str, Any] = {}
    for fam, (_, members) in families.items():
        out[fam] = {"n_tests": len(members)}
        for side in _SIDES:
            holm = _holm({k: p[side][k] for k in members})
            out[fam][side] = {
                "quoted_manipulation_test_holm_p": float(holm[quoted]),
                "below_alpha_after_holm": sorted(k for k in members if holm[k] < alpha),
            }
    for fam in out:  # the one-sided column is D171's, or this block is about another test
        if out[fam]["one_sided"]["below_alpha_after_holm"] != sorted(
            k for k, v in _holm({k: tails[k] for k in families[fam][1]}).items() if v < alpha
        ):
            raise SystemExit(f"{fam}: the one-sided column is not D171's")
    corrected = [fam for fam in out if out[fam]["n_tests"] > 1]

    def side_summary(side: str) -> dict[str, Any]:
        below = [fam for fam in corrected if quoted in out[fam][side]["below_alpha_after_holm"]]
        values = [out[fam][side]["quoted_manipulation_test_holm_p"] for fam in corrected]
        return {
            "quoted_manipulation_test_raw_p": float(p[side][quoted]),
            "quoted_hand_test_raw_p": float(p[side][quoted_hand]),
            "families_with_a_correction_in_which_the_quoted_manipulation_test_is_below_alpha": below,
            "n_families_with_a_correction_in_which_it_is_below_alpha": len(below),
            "quoted_manipulation_test_holm_p_min": min(values),
            "quoted_manipulation_test_holm_p_max": max(values),
            "n_tests_below_alpha_in_every_family_they_are_in": sum(
                1
                for k in tails
                if all(k in out[fam][side]["below_alpha_after_holm"] for fam in out if k in families[fam][1])
            ),
        }

    two_sided = ("doubled", "point_probability")
    summaries = {side: side_summary(side) for side in _SIDES}
    return {
        "decision": "D181",
        "status": "post_hoc",
        "scope": (
            "added to the D158 file by a third hostile reading, of the side of the tests D162 and D171 "
            "corrected; no field outside this block changed"
        ),
        "how_the_side_was_chosen": (
            "D158 computed the upper tail after the counts were known; no side was registered. The "
            "two two-sided readings here were written down after every p-value was known too."
        ),
        "two_sided_p": {
            "doubled": "twice the smaller tail of the exact null distribution, capped at one",
            "point_probability": (
                "probability of every shared count no more likely than the observed one, as Fisher's "
                "exact test takes it"
            ),
        },
        "tests_with_the_observed_count_in_the_lower_tail": sorted(lower_tail),
        "raw_p": {side: {k: float(v) for k, v in p[side].items()} for side in two_sided},
        "families": out,
        "summary": {
            "n_families_with_a_correction": len(corrected),
            "by_side": summaries,
            "n_two_sided_readings": len(two_sided),
            "n_two_sided_readings_in_which_the_quoted_manipulation_test_is_below_alpha_raw": sum(
                1 for side in two_sided if p[side][quoted] < alpha
            ),
            "max_families_with_a_correction_in_which_it_is_below_alpha_two_sided": max(
                summaries[side]["n_families_with_a_correction_in_which_it_is_below_alpha"] for side in two_sided
            ),
            "quoted_manipulation_test_two_sided_raw_p_min": min(
                summaries[side]["quoted_manipulation_test_raw_p"] for side in two_sided
            ),
            "quoted_manipulation_test_two_sided_raw_p_max": max(
                summaries[side]["quoted_manipulation_test_raw_p"] for side in two_sided
            ),
            "quoted_manipulation_test_two_sided_holm_p_min": min(
                summaries[side]["quoted_manipulation_test_holm_p_min"] for side in two_sided
            ),
            "quoted_manipulation_test_two_sided_holm_p_max": max(
                summaries[side]["quoted_manipulation_test_holm_p_max"] for side in two_sided
            ),
            "min_tests_below_alpha_in_every_family_two_sided": min(
                summaries[side]["n_tests_below_alpha_in_every_family_they_are_in"] for side in two_sided
            ),
        },
    }


def sidedness_sensitivity(labelled: list[dict[str, Any]], tests: dict[str, float]) -> dict[str, Any]:
    """The D181 block on the tests' side, from the same strata as the tests of the file."""
    strata = {
        f"{task}.{name}": cells for task in _BINARY_TASKS for name, cells in test_strata(labelled, task).items()
    }
    tails: dict[str, Fraction] = {}
    for name, cells in strata.items():
        observed, _, dist = _shared_distribution(cells)
        tails[name] = _tail(dist, observed)
        if float(tails[name]) != tests[name]:
            raise SystemExit(f"{name}: the sidedness block's strata do not reproduce the file's p-value")
    return sidedness_block(strata, tails, Fraction(str(ALPHA)))


def _two_by_two_p(pos_a: int, n_a: int, pos_b: int, n_b: int) -> Fraction:
    """Fisher's exact two-sided p (point-probability) that two sets differ in a positive rate."""
    dist = _hypergeom_pmf(n_a + n_b, pos_a + pos_b, n_a)
    at = dist[pos_a]
    return sum((q for q in dist.values() if q <= at), Fraction(0))


def gold_selection_block(pool: list[dict[str, Any]], labelled: list[dict[str, Any]], alpha: Fraction) -> dict[str, Any]:
    """D181: do the gold frames look like the unlabelled frames each estimate sets them beside?

    A gold-corrected estimate takes the model's mean on the unlabelled set and corrects it by the
    model's error on the gold frames. That is unbiased when the gold frames are drawn by chance
    from what the unlabelled frames are drawn from. The rater's label exists on the gold frames
    only, so the assumption cannot be tested on it; the model's answer exists on both, and under
    the assumption its positive count on the gold frames is hypergeometric given the pooled one.
    """
    stored = json.loads(_STORED_PATH.read_text())
    cells: dict[str, Any] = {}
    raw: dict[str, Fraction] = {}
    for corpus in _CORPORA:
        ids = {r["frame_id"] for r in json.loads((_MEMBERSHIP / f"{_ARM_SAMPLE[corpus]}.json").read_text())}
        in_pool = [f for f in pool if f["corpus"] == corpus]
        pool_ids = {f["id"] for f in in_pool}
        gold = [f for f in labelled if f["corpus"] == corpus]
        vendor_unlabelled = [
            {"h": r["hands_visible"], "m": r["manipulation"]}
            for r in stored
            if r["frame_id"] in ids and r["frame_id"] not in pool_ids
        ]
        open_unlabelled = [f["q"] for f in in_pool if not f.get("r")]
        cells[corpus] = {}
        for task in _BINARY_TASKS:
            cells[corpus][task] = {}
            for arm, jkey, unlabelled in (("vendor", "g", vendor_unlabelled), ("open", "q", open_unlabelled)):
                pos_gold = sum(1 for f in gold if _binary(task, f[jkey]))
                pos_un = sum(1 for a in unlabelled if _binary(task, a))
                value = _two_by_two_p(pos_gold, len(gold), pos_un, len(unlabelled))
                raw[f"{corpus}.{task}.{arm}"] = value
                cells[corpus][task][arm] = {
                    "n_gold": len(gold),
                    "model_positive_on_gold": pos_gold,
                    "n_unlabelled": len(unlabelled),
                    "model_positive_on_unlabelled": pos_un,
                    "rate_on_gold": pos_gold / len(gold),
                    "rate_on_unlabelled": pos_un / len(unlabelled),
                    "gold_minus_unlabelled_pp": 100 * (pos_gold / len(gold) - pos_un / len(unlabelled)),
                    "fisher_exact_p_two_sided": float(value),
                }
    holm = _holm(raw)
    return {
        "decision": "D181",
        "status": "post_hoc",
        "what": (
            "for each corpus, task and model arm, the model's positive rate on the gold frames against "
            "its rate on the unlabelled frames that arm's gold-corrected estimate uses; Fisher's exact "
            "test, two-sided, in rational arithmetic"
        ),
        "what_it_cannot_show": (
            "that the rater's labels, or the model's errors, are distributed on the gold frames as on "
            "the unlabelled ones: no unlabelled frame has a rater label. A test that does not reject "
            "at these gold counts leaves room for a difference of several points."
        ),
        "cells": cells,
        "summary": {
            "n_tests": len(raw),
            "min_raw_p": float(min(raw.values())),
            "n_below_alpha_raw": sum(1 for v in raw.values() if v < alpha),
            "n_below_alpha_after_holm": sum(1 for v in holm.values() if v < alpha),
            "max_abs_gold_minus_unlabelled_pp": max(
                abs(arm["gold_minus_unlabelled_pp"])
                for per_task in cells.values()
                for per_arm in per_task.values()
                for arm in per_arm.values()
            ),
            "n_gold_min": min(arm["n_gold"] for t in cells.values() for a in t.values() for arm in a.values()),
            "n_gold_max": max(arm["n_gold"] for t in cells.values() for a in t.values() for arm in a.values()),
        },
    }


def _detectable(pos_total: int, n_gold: int, n_un: int, alpha: Fraction) -> dict[str, Any]:
    """What one cell's two-sided exact test could have told apart, the pooled positive count fixed.

    The test of `_two_by_two_p` is a function of the gold frames' positive count alone once the
    pooled count is fixed. This walks every count that margin allows and returns the range the
    test does not put below `alpha`, and the difference in rate (gold minus unlabelled) at the
    first count outside it on each side. `None` on a side means no count on that side is below
    the level: the test could not have reported a difference in that direction however large.
    """
    dist = _hypergeom_pmf(n_gold + n_un, pos_total, n_gold)

    def p_at(k: int) -> Fraction:
        return sum((q for q in dist.values() if q <= dist[k]), Fraction(0))

    def diff_pp(k: int) -> float:
        return float(100 * (Fraction(k, n_gold) - Fraction(pos_total - k, n_un)))

    kept = sorted(k for k in dist if p_at(k) >= alpha)
    lo, hi = kept[0], kept[-1]
    if kept != list(range(lo, hi + 1)):
        raise SystemExit("the counts an exact test does not put below the level are not one run")
    above = diff_pp(hi + 1) if hi + 1 in dist else None
    below = diff_pp(lo - 1) if lo - 1 in dist else None
    sides = [abs(v) for v in (above, below) if v is not None]
    return {
        "gold_positive_counts_not_below_alpha": [lo, hi],
        "largest_abs_difference_not_below_alpha_pp": max(abs(diff_pp(lo)), abs(diff_pp(hi))),
        "smallest_difference_below_alpha_gold_higher_pp": above,
        "smallest_difference_below_alpha_gold_lower_pp": below,
        "smallest_detectable_abs_difference_pp": min(sides) if sides else None,
    }


def gold_selection_power_block(selection: dict[str, Any], alpha: Fraction) -> dict[str, Any]:
    """D192: what D181's gold-selection tests could have seen, and the corpora taken together.

    D181 ran twelve tests of 30 to 63 gold frames each, reported that none is below the level and
    called that weak reassurance, with "several points" for how weak. This block replaces the
    words with the counts: for each cell the smallest difference the test could have put below the
    level, and for each task and arm one exact test over the three corpora (the gold frames'
    positive count summed, its null distribution the convolution of the corpora's
    hypergeometrics), which uses every gold frame at once. Reads D181's cells and nothing else.
    """
    cells: dict[str, Any] = {}
    pooled: dict[str, Any] = {}
    strata: dict[str, list[tuple[int, int, int, int]]] = {}
    for corpus, per_task in selection["cells"].items():
        cells[corpus] = {}
        for task, per_arm in per_task.items():
            cells[corpus][task] = {}
            for arm, cell in per_arm.items():
                pos_gold, n_gold = cell["model_positive_on_gold"], cell["n_gold"]
                pos_un, n_un = cell["model_positive_on_unlabelled"], cell["n_unlabelled"]
                found = _detectable(pos_gold + pos_un, n_gold, n_un, alpha)
                lo, hi = found["gold_positive_counts_not_below_alpha"]
                if not lo <= pos_gold <= hi:
                    raise SystemExit(f"{corpus} {task} {arm}: D181's test is not below the level and its count is outside the run")
                cells[corpus][task][arm] = found
                strata.setdefault(f"{task}.{arm}", []).append((pos_gold, n_gold - pos_gold, pos_un, n_un - pos_un))
    for name, cells_of in strata.items():
        observed, expected, dist = _shared_distribution(cells_of)
        two = _two_sided(dist, observed)
        pooled[name] = {
            "n_corpora": len(cells_of),
            "n_gold": sum(both + a_only for both, a_only, _, _ in cells_of),
            "model_positive_on_gold": observed,
            "expected_if_gold_is_a_chance_draw": float(expected),
            "p_two_sided_point_probability": float(two["point_probability"]),
            "p_two_sided_doubled": float(two["doubled"]),
        }
    flat = [arm for per_task in cells.values() for per_arm in per_task.values() for arm in per_arm.values()]
    detectable = [c["smallest_detectable_abs_difference_pp"] for c in flat]
    if any(v is None for v in detectable):
        raise SystemExit("a gold-selection cell has no count on either side below the level")
    observed_max = selection["summary"]["max_abs_gold_minus_unlabelled_pp"]
    return {
        "decision": "D192",
        "status": "post_hoc",
        "scope": (
            "added to the D158 file by a fourth hostile reading, of how little D181's gold-selection "
            "check could have seen; no field outside this block changed"
        ),
        "what": (
            "per cell, the gold positive counts D181's two-sided exact test does not put below the "
            "level with the pooled count fixed, and the difference in rate at the first count outside "
            "them; per task and model arm, one exact test over the three corpora"
        ),
        "what_it_cannot_show": (
            "anything D181's check cannot: no unlabelled frame has a rater label. The four pooled "
            "tests are not four independent looks: the two arms and the two tasks answer on the same "
            "gold frames. Both analyses were written down after D181's twelve values were known."
        ),
        "cells": cells,
        "pooled_over_corpora": pooled,
        "summary": {
            "n_cells": len(flat),
            "smallest_detectable_abs_difference_pp_min": min(detectable),
            "smallest_detectable_abs_difference_pp_max": max(detectable),
            "n_cells_whose_smallest_detectable_difference_exceeds_the_largest_observed": sum(
                1 for v in detectable if v > observed_max
            ),
            "n_cells_in_which_no_higher_gold_rate_is_below_alpha": sum(
                1 for c in flat if c["smallest_difference_below_alpha_gold_higher_pp"] is None
            ),
            "n_cells_in_which_no_lower_gold_rate_is_below_alpha": sum(
                1 for c in flat if c["smallest_difference_below_alpha_gold_lower_pp"] is None
            ),
            "n_pooled_tests": len(pooled),
            "pooled_n_gold_min": min(v["n_gold"] for v in pooled.values()),
            "pooled_n_gold_max": max(v["n_gold"] for v in pooled.values()),
            "pooled_min_p_point_probability": min(v["p_two_sided_point_probability"] for v in pooled.values()),
            "pooled_min_p_doubled": min(v["p_two_sided_doubled"] for v in pooled.values()),
            "n_pooled_below_alpha_point_probability": sum(
                1 for v in pooled.values() if v["p_two_sided_point_probability"] < alpha
            ),
            "n_pooled_below_alpha_doubled": sum(1 for v in pooled.values() if v["p_two_sided_doubled"] < alpha),
        },
    }


def holm_family_sensitivity(labelled: list[dict[str, Any]], tests: dict[str, float]) -> dict[str, Any]:
    """The D171 block, from the same strata as the tests of the file."""
    strata = {
        f"{task}.{name}": cells for task in _BINARY_TASKS for name, cells in test_strata(labelled, task).items()
    }
    tails: dict[str, Fraction] = {}
    for name, cells in strata.items():
        observed, _, dist = _shared_distribution(cells)
        tails[name] = _tail(dist, observed)
        if float(tails[name]) != tests[name]:
            raise SystemExit(f"{name}: the family block's strata do not reproduce the file's p-value")
    return family_sensitivity_block(strata, tails, Fraction(str(ALPHA)))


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

    selection = gold_selection_block(pool, labelled, Fraction(str(ALPHA)))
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
        "audit": audit_block(pool, labelled, review, tests),
        "holm_family_sensitivity": holm_family_sensitivity(labelled, tests),
        "sidedness_sensitivity": sidedness_sensitivity(labelled, tests),
        "gold_selection_check": selection,
        "gold_selection_power": gold_selection_power_block(selection, Fraction(str(ALPHA))),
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
