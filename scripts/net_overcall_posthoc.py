"""Paired test of net over-calling: does the judge's *prevalence* exceed the rater's? (D103)

`scripts/cluster_posthoc.py` reports the direction of judge error as two conditional rates, a
false-positive rate over frames the rater scored negative and a false-negative rate over frames
the rater scored positive, with a Fisher's exact p-value for the difference between them. That
p-value tests whether the two *rates* are equal. It does not test whether the judge's prevalence
is biased: a prevalence moves by the difference of the two error *counts* over all frames, and
when the rater scores most frames positive a small false-negative rate over the large positive
class can cancel a large false-positive rate over the small negative class.

The test of that second question is the paired one. Each gold frame carries a judge label and a
rater label; the judge's prevalence on the sample exceeds the rater's by exactly
(over-calls - under-calls) / n; and under the null of no net bias a discordant frame is equally
likely to be an over-call or an under-call. This script reports, for each judge, task and
scope:

- the discordant counts and the net bias in percentage points, (over - under) / n;
- the exact two-sided McNemar p-value, i.e. a binomial test of `over` out of `over + under`
  against one half;
- the share of discordant frames that are over-calls, with an exact Clopper-Pearson interval.

Scopes are the pooled 153 frames, each corpus separately, and the batch and pace subsets of
`scripts/cluster_posthoc.py` plus the second batch on its own. The per-corpus scope matters
because the pooled sample is not a sample of any one population: it is 63, 60 and 30 frames
from three corpora, and the published figures under audit are per corpus.

Counts come from `cluster_posthoc._judge_error_block`, so they cannot differ from the ones the
paper already prints. Reads only `space/public/data/frames.json`; makes no network call and
modifies no other artifact. Post hoc: nothing here was registered.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from scipy.stats import binomtest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from cluster_posthoc import _FRAMES_PATH, _judge_error_block, canonicalise  # noqa: E402

_OUT_PATH = _ROOT / "data" / "net_overcall_posthoc.json"
_BATCH_CUT = "2026-09-04"  # same cut as cluster_posthoc._error_direction_both_judges
_TASKS = ("hand_ge1", "manipulation")
_CORPORA = ("egocentric-10k", "epic-kitchens-100", "ego4d")
ALPHA = 0.05


def paired_cell(over: int, under: int, n: int) -> dict[str, Any]:
    """Exact paired comparison of judge and rater prevalence from the two discordant counts."""
    if min(over, under) < 0 or over + under > n or n <= 0:
        raise ValueError(f"impossible paired counts: over={over} under={under} n={n}")
    discordant = over + under
    cell: dict[str, Any] = {
        "n": n,
        "over": over,
        "under": under,
        "discordant": discordant,
        "net_bias_pp": 100.0 * (over - under) / n,
    }
    if discordant == 0:
        # No discordant frame: the exact test has no data and its p-value is 1 by convention.
        cell.update(
            mcnemar_exact_p=1.0,
            over_share_of_discordant=None,
            over_share_ci95=None,
            net_overcall_significant=False,
        )
        return cell
    test = binomtest(over, discordant, 0.5, alternative="two-sided")
    ci = test.proportion_ci(confidence_level=0.95, method="exact")
    p = float(test.pvalue)
    cell.update(
        mcnemar_exact_p=p,
        over_share_of_discordant=over / discordant,
        over_share_ci95={"lo": float(ci.low), "hi": float(ci.high)},
        net_overcall_significant=bool(over > under and p < ALPHA),
    )
    return cell


def _scope(frames: list[dict[str, Any]], jkey: str) -> dict[str, Any]:
    block = _judge_error_block(frames, jkey)
    return {t: paired_cell(block[t]["over"], block[t]["under"], block["n"]) for t in _TASKS}


def run() -> dict[str, Any]:
    frames = [f for f in json.loads(_FRAMES_PATH.read_text()) if f.get("r")]
    subsets = {
        "first_batch_93": [f for f in frames if f["r"]["at"] < _BATCH_CUT],
        "second_batch_60": [f for f in frames if f["r"]["at"] >= _BATCH_CUT],
        "excluding_le_2s": [f for f in frames if f["r"]["s"] > 2],
    }
    judges: dict[str, Any] = {}
    for jname, jkey in (("gemini-2.5-flash", "g"), ("qwen3-vl", "q")):
        judges[jname] = {
            "overall": _scope(frames, jkey),
            "per_corpus": {c: _scope([f for f in frames if f["corpus"] == c], jkey) for c in _CORPORA},
            "sensitivity": {name: _scope(fs, jkey) for name, fs in subsets.items()},
        }
    cells = [
        cell
        for j in judges.values()
        for scope in (j["overall"], *j["per_corpus"].values())
        for cell in scope.values()
    ]
    payload = {
        "decision": "D103",
        "status": "post_hoc",
        "test": "exact two-sided McNemar (binomial on discordant pairs, p0 = 0.5)",
        "alpha": ALPHA,
        "multiplicity": "none applied; every p-value is raw",
        "n_primary": len(frames),
        "n_cells_overall_and_per_corpus": len(cells),
        "n_cells_net_overcall_significant": sum(1 for c in cells if c["net_overcall_significant"]),
        "judges": judges,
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
