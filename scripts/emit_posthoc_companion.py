"""Post-hoc companions: the PPI++ coverage caveat beside the measurement card and beside the
Space's data, in files of their own that no registered surface reads (`docs/DECISIONS.md` D140).

D120 put the caveat (D113, D119) into the README, the writeup, the blog draft and the handoff.
The measurement card and the Space were left without it. A fourth-wave branch wrote it into
`MEASUREMENT_CARD.json` and `space/public/data/stats.json` through `scripts/emit_card.py` and
`scripts/export_space_data.py`; the registered-boundary gate refused, because those two scripts
are on the path of a registered verdict and D121 lets nothing on that path name a post-hoc
artifact (D134). The refusal was right: a card whose claims are computed partly from a post-hoc
simulation can have a claim changed by one.

This script is the other way round. It reads the committed card and the committed simulation
and writes two files that are post hoc by construction:

    MEASUREMENT_CARD.POSTHOC.json            beside the card; names the card's claims it qualifies
    space/public/data/posthoc_caveats.json   beside the Space's stats; the page fetches it on its own

The reference runs one way. The companions name the card (its content digest, and the
`record_ref` of each interval claim); the card, `stats.json`, `frames.json` and every script
that writes them name neither companion. Deleting both companions leaves every registered
surface byte for byte what it was and the Space still renders. Neither file holds a boolean, a
verdict key or the name of a hypothesis; `scripts/check_registered_boundaries.py` rule 12
refuses one that does.

Every figure comes from `data/ppi_coverage_posthoc.json` through
`scripts/render_coverage_caveat.py`, whose refusals apply here: an interval the simulation was
not run on, or wording the artifact stopped supporting, writes nothing and exits nonzero.

    python3 scripts/emit_posthoc_companion.py           # make posthoc-companion
    python3 scripts/emit_posthoc_companion.py --check   # make check-posthoc-companion
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_coverage_caveat as caveat  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
DECISION = "D140"
CARD = "MEASUREMENT_CARD.json"
WAVE4 = "data/wave4_analysis.json"
COVERAGE = "data/ppi_coverage_posthoc.json"
CARD_COMPANION = "MEASUREMENT_CARD.POSTHOC.json"
SPACE_COMPANION = "space/public/data/posthoc_caveats.json"
OUTPUTS: tuple[str, ...] = (CARD_COMPANION, SPACE_COMPANION)
STATUS = "post_hoc"
_INTERVAL_RECORD_TYPE = "PrevalenceEstimate"
_SOURCE_DECISIONS = ("D113", "D119")

_STANDING = (
    "Post hoc and not pre-registered. Nothing here is a claim of the measurement card, changes a "
    "claim, an interval or a verdict of it, or is read by the script that writes it. It says how "
    "far the label on the card's gold-corrected intervals can be trusted at the gold sizes held."
)


class CompanionError(RuntimeError):
    """The card and the simulation no longer line up, so no companion can be written."""


def _load(root: Path, rel: str) -> Any:
    return json.loads((root / rel).read_text())


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _cell_numbers(cell: caveat.CellCoverage) -> dict[str, Any]:
    return {
        "status": STATUS,
        "stated_level": cell.level,
        "n_gold": cell.n_gold,
        "n_populations": cell.n_populations,
        "replicates": cell.replicates,
        "min_coverage": cell.min_coverage,
        "min_coverage_population": cell.min_coverage_population,
        "max_miss_above_truth": cell.max_miss_above_truth,
        "max_miss_below_truth": cell.max_miss_below_truth,
    }


def cells(root: Path = _ROOT) -> list[tuple[str, dict[str, Any], caveat.CellCoverage]]:
    """(card record_ref, the estimate as `data/wave4_analysis.json#ppi` holds it, its simulated
    cell), in the card's order. Refuses unless the card's interval claims and the estimates are
    the same set, and each simulated cell was run on the interval the card prints."""
    card = _load(root, CARD)
    refs = [c["record_ref"] for c in card["claims"] if c["record_type"] == _INTERVAL_RECORD_TYPE]
    estimates: dict[str, dict[str, Any]] = {}
    for by_task in _load(root, WAVE4)["ppi"].values():
        for estimate in by_task.values():
            ref = f"{estimate['corpus']}/{estimate['task']}/{estimate['prompt_variant']}/{estimate['judge']}"
            estimates[ref] = estimate
    if len(set(refs)) != len(refs) or set(refs) != set(estimates):
        raise CompanionError(
            f"{CARD}'s {_INTERVAL_RECORD_TYPE} claims and {WAVE4}#ppi are not the same set of intervals: "
            f"{sorted(set(refs) ^ set(estimates))}"
        )
    out = []
    for ref in refs:
        estimate = estimates[ref]
        ci = estimate["ppi"]["ci"]
        cell = caveat.open_judge_cell(estimate["corpus"], estimate["task"], ci["lo"], ci["hi"], root)
        if cell.n_gold != int(estimate["ppi"]["n_gold"]) or cell.level != float(ci["level"]):
            raise CompanionError(f"{ref}: the simulated cell's gold size or level is not the card interval's")
        out.append((ref, estimate, cell))
    return out


def card_companion(root: Path = _ROOT) -> dict[str, Any]:
    card = _load(root, CARD)
    facts = caveat.facts(root)
    return {
        "decision": DECISION,
        "status": STATUS,
        "standing": _STANDING,
        "qualifies": {
            "file": CARD,
            "content_digest": card["content_digest"],
            "record_type": _INTERVAL_RECORD_TYPE,
            "n_claims_qualified": len(cells(root)),
        },
        "source": {"file": COVERAGE, "sha256": _sha256(root / COVERAGE), "decisions": list(_SOURCE_DECISIONS)},
        "written_by": "scripts/emit_posthoc_companion.py",
        "summary": caveat.card_summary_statement(facts),
        "intervals": [
            {
                "record_ref": ref,
                "corpus": estimate["corpus"],
                "task": estimate["task"],
                "interval_qualified": {"lo": estimate["ppi"]["ci"]["lo"], "hi": estimate["ppi"]["ci"]["hi"]},
                "coverage_posthoc": _cell_numbers(cell),
                "statement": caveat.card_interval_suffix(cell).strip(),
            }
            for ref, estimate, cell in cells(root)
        ],
    }


def space_companion(root: Path = _ROOT) -> dict[str, Any]:
    cov = _load(root, COVERAGE)
    summary = cov["summary"]
    by_corpus: dict[str, dict[str, Any]] = {}
    gold = []
    for _, estimate, cell in cells(root):
        ci = estimate["ppi"]["ci"]
        by_corpus.setdefault(estimate["corpus"], {})[estimate["task"]] = {
            **_cell_numbers(cell), "lo": ci["lo"], "hi": ci["hi"],
        }
        gold.append(cell.n_gold)
    caveat.facts(root)  # the refusals that guard the prose guard the page's sentence too
    return {
        "decision": DECISION,
        "status": STATUS,
        "standing": _STANDING,
        "claim_ref": f"{COVERAGE}#prevalence",
        "decisions": list(_SOURCE_DECISIONS),
        "card_companion": CARD_COMPANION,
        "source_sha256": _sha256(root / COVERAGE),
        "level": float(cov["level"]),
        "replicates": int(cov["replicates"]),
        "n_populations": len(cov["scenarios"]),
        "gold_per_arm": {"min": min(gold), "max": max(gold)},
        "prevalence_coverage": {"min": summary["prevalence_min_coverage"], "max": summary["prevalence_max_coverage"]},
        "margin_coverage": {"min": summary["margin_min_coverage"], "max": summary["margin_max_coverage"]},
        "ppi_coverage": by_corpus,
    }


def _dump(payload: dict[str, Any], indent: int) -> str:
    return json.dumps(payload, indent=indent, sort_keys=True, ensure_ascii=False) + "\n"


def render_all(root: Path = _ROOT) -> dict[str, str]:
    """Each companion's full text. The Space file is indented as `stats.json` is."""
    return {CARD_COMPANION: _dump(card_companion(root), 2), SPACE_COMPANION: _dump(space_companion(root), 1)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 if a companion is stale or missing")
    parser.add_argument("--root", type=Path, default=_ROOT)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        rendered = render_all(root)
    except (caveat.CaveatError, CompanionError) as error:
        print(f"posthoc-companion: REFUSING: {error}", file=sys.stderr)
        return 1
    changed = [rel for rel, text in rendered.items() if not (root / rel).is_file() or (root / rel).read_text() != text]
    if args.check:
        for rel in changed:
            print(
                f"posthoc-companion: {rel} is not what {CARD} and {COVERAGE} render -- run `make posthoc-companion`",
                file=sys.stderr,
            )
        if not changed:
            print(f"check-posthoc-companion: {len(rendered)} post-hoc companions are what {CARD} and {COVERAGE} render")
        return 1 if changed else 0
    for rel in changed:
        (root / rel).write_text(rendered[rel])
    print(f"posthoc-companion: {len(changed)} of {len(rendered)} files rewritten" + (f": {', '.join(changed)}" if changed else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
